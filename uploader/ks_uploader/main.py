# -*- coding: utf-8 -*-
from __future__ import annotations

import asyncio
import base64
import inspect
import os
from datetime import datetime
from pathlib import Path

from patchright.async_api import Page
from patchright.async_api import Playwright
from patchright.async_api import async_playwright

from conf import DEBUG_MODE, LOCAL_CHROME_HEADLESS, LOCAL_CHROME_PATH
from uploader.base_video import BaseVideoUploader
from utils.base_social_media import set_init_script
from utils.files_times import get_absolute_path
from utils.login_qrcode import build_login_qrcode_path
from utils.login_qrcode import decode_qrcode_from_path
from utils.login_qrcode import print_terminal_qrcode
from utils.login_qrcode import remove_qrcode_file
from utils.login_qrcode import save_data_url_image
from utils.log import kuaishou_logger

KUAISHOU_UPLOAD_URL = "https://cp.kuaishou.com/article/publish/video"
KUAISHOU_MANAGE_URL = "https://cp.kuaishou.com/article/manage/video?status=2&from=publish"
KUAISHOU_LOGIN_URL = "https://passport.kuaishou.com/pc/account/login/?sid=kuaishou.web.cp.api&callback=https%3A%2F%2Fcp.kuaishou.com%2Frest%2Finfra%2Fsts%3FfollowUrl%3Dhttps%253A%252F%252Fcp.kuaishou.com%252Farticle%252Fpublish%252Fvideo%26setRootDomain%3Dtrue"
KUAISHOU_UPLOAD_URL_PATTERN = "**/article/publish/video**"
KUAISHOU_MANAGE_URL_PATTERN = "**/article/manage/video?status=2&from=publish**"
KUAISHOU_COOKIE_INVALID_SELECTOR = "div.names div.container div.name:text('机构服务')"
KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE = "immediate"
KUAISHOU_PUBLISH_STRATEGY_SCHEDULED = "scheduled"
KUAISHOU_UPLOAD_TIMEOUT_SECONDS = 480
KUAISHOU_PUBLISH_ATTEMPTS = 3

# 快手图文配乐默认候选：(搜索词, 抽屉行显示的完整曲名, 歌手)。
# 这只是开箱默认值，可用 CLI `--bgm` 覆盖（可重复传，按顺序试）：
#   --bgm "曲名"                  只按搜索词找，行内含该词即算命中
#   --bgm "搜索词|完整曲名|歌手"   精确到曲名+歌手（推荐，避免同名曲误选）
#   --bgm none                    不选配乐（跳过配乐硬门）
# 未传 --bgm 时用下面两首已实测能搜到并选中的默认曲目；候选全部
# 搜不到/选不上时抛错中止上传，绝不无配乐发布。
# 注意：曲名括号以抽屉 DOM 实测为准——故宫是半角 (二胡曲)，汉宫是全角
# （古筝独奏）。
KS_NOTE_BGM_CANDIDATES = [
    ("故宫的记忆", "故宫的记忆(二胡曲)", "刘连国"),
    ("汉宫秋月", "汉宫秋月（古筝独奏）", "项斯华"),
]


def parse_bgm_candidates(values):
    """把 CLI `--bgm` 的取值解析成候选列表。

    values 为 None/空 → 返回默认候选 KS_NOTE_BGM_CANDIDATES；
    含 "none"（不分大小写）→ 返回空列表，表示不选配乐；
    每项格式 "搜索词" 或 "搜索词|完整曲名|歌手"（完整曲名/歌手可省略，
    省略时完整曲名回退为搜索词、歌手为空字符串表示不校验歌手）。
    """
    if not values:
        return list(KS_NOTE_BGM_CANDIDATES)
    candidates = []
    for raw in values:
        text = str(raw).strip()
        if not text:
            continue
        if text.lower() == "none":
            return []
        parts = [part.strip() for part in text.split("|")]
        term = parts[0]
        full_title = parts[1] if len(parts) > 1 and parts[1] else term
        singer = parts[2] if len(parts) > 2 else ""
        candidates.append((term, full_title, singer))
    return candidates or list(KS_NOTE_BGM_CANDIDATES)


def _norm_parens(s: str) -> str:
    """括号归一：全角（）→ 半角 ()，避免抽屉曲名括号形态变化导致匹配失败。"""
    return s.replace("（", "(").replace("）", ")")


def _msg(emoji: str, text: str) -> str:
    return f"{emoji} {text}"


async def _dump_page_debug(page, tag: str) -> str:
    """出错时保存整页截图 + 当前 HTML，返回保存目录，便于对照新 DOM 修选择器。"""
    import time
    base = Path("ks_debug")
    base.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    try:
        await page.screenshot(path=str(base / f"{tag}_{ts}.png"), full_page=True)
    except Exception:
        pass
    try:
        (base / f"{tag}_{ts}.html").write_text(await page.content(), encoding="utf-8")
    except Exception:
        pass
    return str(base.resolve())


async def _focus_desc_editor(page) -> None:
    """定位并聚焦快手发布页的『描述』编辑区。

    快手创作者中心 DOM 时有改版，旧的
        get_by_text("描述").locator("xpath=following-sibling::div")
    一旦结构变化就会干等 30s 超时。这里按多种策略依次尝试（都锚定在「描述」
    标签附近，避免误点到标题框），每种短超时快速失败；全部失败则保存截图/HTML
    供排查后抛出明确错误，而不是无脑超时。
    """
    label = page.get_by_text("描述")  # 默认子串匹配，"作品描述" 等也能命中
    strategies = [
        # 旧结构：『描述』相邻 div
        lambda: label.locator("xpath=following-sibling::div"),
        # 新版描述区通常是紧随其后的富文本可编辑区
        lambda: label.locator("xpath=following::div[@contenteditable='true'][1]"),
        # 同容器内的可编辑区
        lambda: label.locator("xpath=ancestor::*[1]//div[@contenteditable='true'][1]"),
        # 兜底：其后第一个任意可编辑元素
        lambda: label.locator("xpath=following::*[@contenteditable='true'][1]"),
    ]
    last_err = None
    for i, make in enumerate(strategies):
        try:
            loc = make().first
            await loc.wait_for(state="visible", timeout=8000)
            await loc.click(force=True)
            if i > 0:
                kuaishou_logger.warning(_msg(
                    "⚠️", f"描述区改用回退策略#{i}定位成功（快手可能已改版，建议核对选择器）"))
            return
        except Exception as e:  # noqa: BLE001
            last_err = e
    dbg = await _dump_page_debug(page, "desc_not_found")
    raise RuntimeError(
        f"未能定位快手『描述』编辑区（疑似发布页改版）。已保存截图/HTML 到 {dbg}，"
        f"请据此更新选择器。最后错误: {last_err}")


async def _click_visible_publish_confirm(page: Page) -> bool:
    """Confirm an already-open Ant Design publish dialog before touching the page behind it."""
    modal = page.locator("div.ant-modal-confirm-centered:visible").first
    if not await modal.count():
        return False

    primary_button = modal.locator("button.ant-btn-primary:visible").first
    if not await primary_button.count():
        raise RuntimeError("快手发布确认弹窗已显示，但未找到可点击的主按钮")

    await primary_button.click(timeout=8000)
    return True


def _print_ks_qrcode(qrcode_content: str, qrcode_path: Path) -> None:
    try:
        print_terminal_qrcode(qrcode_content, qrcode_path, "快手APP", compact=False, border=2)
    except TypeError as exc:
        if "unexpected keyword argument 'compact'" not in str(exc):
            raise
        kuaishou_logger.warning(_msg("😵", "检测到旧版二维码打印函数，小人切回兼容模式继续登录"))
        print_terminal_qrcode(qrcode_content, qrcode_path, "快手APP")


async def _emit_qrcode_callback(qrcode_callback, payload: dict):
    if not qrcode_callback:
        return

    callback_result = qrcode_callback(payload)
    if inspect.isawaitable(callback_result):
        await callback_result


def _build_login_result(
    success: bool,
    status: str,
    message: str,
    account_file: str,
    qrcode: dict | None = None,
    current_url: str = "",
) -> dict:
    return {
        "success": success,
        "status": status,
        "message": message,
        "account_file": str(account_file),
        "qrcode": qrcode,
        "current_url": current_url,
    }


async def _is_ks_cookie_invalid(page: Page, timeout: int = 5000) -> bool:
    try:
        await page.wait_for_selector(KUAISHOU_COOKIE_INVALID_SELECTOR, timeout=timeout)
        return True
    except Exception:
        return False


async def _extract_ks_qrcode_src(page: Page) -> str:
    login_form = page.locator("main#login-form").first
    await login_form.wait_for(state="visible", timeout=30000)

    # The passport page defaults to password login; the QR hides behind the
    # "扫码登录" tab. Without this click the QR element never appears
    # (this was the 08:16 login failure: 15s timeout on the QR img).
    try:
        await page.get_by_text("扫码登录", exact=True).first.click(timeout=15000)
        kuaishou_logger.info(_msg("🖱️", "已点「扫码登录」页签"))
    except Exception as exc:
        kuaishou_logger.warning(_msg("😵", f"点「扫码登录」失败，继续等码图: {exc}"))

    qrcode_img = login_form.locator('div.qr-login img[alt="qrcode"]').first
    # Wait for the QR *container* to be visible, not the img inside it:
    # the img stays a hidden/placeholder node until the QR draws, so
    # waiting on the img itself times out (15s) even though the QR renders
    # fine on screen. The container is what we screenshot below.
    qr_box = login_form.locator("div.qr-login").first
    await qr_box.wait_for(state="visible", timeout=30000)
    # Give the QR time to draw before capturing it.
    await asyncio.sleep(8)

    # The img's data-URI src stays a ~718-char placeholder (the Kuaishou
    # logo); the real QR is rendered on screen, not in the src. Screenshot
    # the QR container element instead and return it as a data URI, so the
    # downstream save/decode/terminal-print flow works unchanged.
    shot = await qr_box.screenshot()
    if not shot:
        raise RuntimeError("未获取到快手登录二维码截图")
    qrcode_src = "data:image/png;base64," + base64.b64encode(shot).decode()

    return qrcode_src


async def _save_ks_qrcode(page: Page, account_file: str, previous_qrcode_path: Path | None = None, qrcode_callback=None) -> dict:
    qrcode_src = await _extract_ks_qrcode_src(page)
    qrcode_path = save_data_url_image(qrcode_src, build_login_qrcode_path(account_file, suffix="ks_login_qrcode"))

    if previous_qrcode_path and previous_qrcode_path != qrcode_path:
        if remove_qrcode_file(previous_qrcode_path):
            kuaishou_logger.info(_msg("🧹", f"临时二维码文件已清理: {previous_qrcode_path}"))

    kuaishou_logger.info(_msg("🖼️", f"二维码已经准备好啦，已保存到: {qrcode_path}"))
    qrcode_content = decode_qrcode_from_path(qrcode_path)
    if qrcode_content:
        _print_ks_qrcode(qrcode_content, qrcode_path)
    else:
        kuaishou_logger.warning(_msg("😵", f"终端没法完整显示二维码，请打开 {qrcode_path} 扫码"))

    qrcode_info = {
        "image_path": str(qrcode_path),
        "image_data_url": qrcode_src,
    }
    await _emit_qrcode_callback(qrcode_callback, qrcode_info)
    return qrcode_info


async def _is_ks_qrcode_expired(page: Page) -> bool:
    expired_box = page.locator("div.qrcode-status.qrcode-status-timeout").first
    try:
        if not await expired_box.count():
            return False
        return await expired_box.is_visible()
    except Exception:
        return False


async def _is_ks_login_page_gone(page: Page) -> bool:
    try:
        login_form = page.locator("main#login-form").first
        if not await login_form.count():
            return True
        return not await login_form.is_visible()
    except Exception:
        return True


_COOKIE_AUTH_CACHE: dict[str, float] = {}
_COOKIE_AUTH_CACHE_TTL = 600  # 同一进程 10 分钟内复用一次通过的校验结果


async def cookie_auth(account_file):
    # 应急旁路（2026-11-26 快手上传批）：KS_SKIP_PRECHECK=1 时直接放行。
    # 背景：快手上传页的登录态经慢网络加载极不稳定，cookie_auth 单次通过率
    # 已跌到约 1/3，且上传流程要连过两次校验（ks_setup + validate_base_args），
    # 导致活会话也被挡在门外；但同一会话 20:36 的 login 仍能通过，说明会话
    # 本身活着，堵点在校验页加载而不在会话。放行后真正的门由主上传浏览器把
    # 守：它加载上传页并等上传按钮 60s，会话若真死会在那里超时失败。
    # 只在已核实会话活着的批次里用，不要当成常规配置。
    if os.environ.get("KS_SKIP_PRECHECK") == "1":
        kuaishou_logger.info(_msg("⏭️", "KS_SKIP_PRECHECK=1，跳过 cookie 预校验（主上传浏览器仍会验证）"))
        return True
    # 同一进程内短时间重复校验直接复用：CLI 上传流程会连调两次 cookie_auth
    #（ks_setup 一次 + validate_base_args 一次），而慢网络下快手上传页的登录
    # 态加载极不稳定——第一次能过、紧接着的第二次连等 3 轮都等不到上传按钮
    #（2026-11-26 实测）。只缓存「通过」的结果；失败不缓存，重新登录后立即生效。
    now = asyncio.get_event_loop().time()
    ts = _COOKIE_AUTH_CACHE.get(str(account_file))
    if ts is not None and now - ts < _COOKIE_AUTH_CACHE_TTL:
        return True
    # 慢网络下快手上传页的登录态加载不稳定：同一会话、同一次启动里，第一
    # 次校验能过、第二次却等满 120s 也等不到上传按钮（2026-11-26 实测）。
    # 单次校验不可靠，整段重试 3 次（每次全新浏览器 + 重新加载页面）才判死。
    # 每轮等上传按钮 60s（实测好时 30-40s 即现；等不到多半是这轮加载坏了，
    # 重开一轮比干等更有效）。
    for attempt in range(1, 4):
        ok = await _cookie_auth_once(account_file)
        if ok:
            _COOKIE_AUTH_CACHE[str(account_file)] = asyncio.get_event_loop().time()
            return True
        if attempt < 3:
            kuaishou_logger.info(_msg("🔁", f"cookie 校验第 {attempt} 次未确认，重试一次"))
            await asyncio.sleep(5)
    return False


async def _cookie_auth_once(account_file):
    async with async_playwright() as playwright:
        if LOCAL_CHROME_PATH:
            browser = await playwright.chromium.launch(headless=True, executable_path=LOCAL_CHROME_PATH)
        else:
            browser = await playwright.chromium.launch(headless=True, channel="chromium")
        try:
            context = await browser.new_context(storage_state=account_file)
            context = await set_init_script(context)
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL, timeout=120000, wait_until="load")
            await page.wait_for_timeout(10000)

            # 正向证明优先：上传按钮存在 = 真正已登录。先等上传按钮（慢网络下
            # 页面要 ~30s 才渲染出登录态），不要先凭「立即登录」判死——介绍页
            # 的登录按钮在慢加载时会短暂出现在 DOM 里，旧顺序（先查登录按钮）
            # 会把活会话误判为失效（2026-11-26 实测：同一会话 check/login 报
            # valid，upload 连续两次报「介绍页」失效，而直接探针 30s 即见上传按钮）。
            try:
                upload_btn = page.locator("button[class^='_upload-btn']")
                await upload_btn.wait_for(state="visible", timeout=60000)
                kuaishou_logger.success(_msg("🥳", "cookie 有效"))
                return True
            except Exception:
                pass

            # 上传按钮始终没出现，才按失效信号判定
            # 检查是否被重定向到登录页
            if "passport.kuaishou.com" in page.url:
                kuaishou_logger.info(_msg("🥹", "cookie 已失效（跳到登录页）"))
                return False

            # 检查是否停留在介绍页（未登录状态显示"立即登录"按钮）
            login_btn = page.get_by_text("立即登录")
            if await login_btn.count() > 0:
                kuaishou_logger.info(_msg("🥹", "cookie 已失效（介绍页）"))
                return False

            # 兜底：旧版检测（"机构服务"元素出现在未登录介绍页）
            if await _is_ks_cookie_invalid(page):
                kuaishou_logger.info(_msg("🥹", "cookie 已失效（机构服务页）"))
                return False
            # 都没命中：保守判定为失效，避免假阳性
            kuaishou_logger.warning(_msg("😵", "无法确认 cookie 有效性，按失效处理"))
            return False
        except Exception as exc:
            kuaishou_logger.warning(_msg("😵", f"cookie 校验时出错，按失效处理: {exc}"))
            return False
        finally:
            await browser.close()


async def ks_setup(account_file, handle=False, return_detail=False, qrcode_callback=None, headless: bool = LOCAL_CHROME_HEADLESS, cdp_url: str | None = None):
    account_file = get_absolute_path(account_file, "ks_uploader")
    if not os.path.exists(account_file) or not await cookie_auth(account_file):
        if not handle:
            result = _build_login_result(False, "cookie_invalid", "cookie文件不存在或已失效", account_file)
            return result if return_detail else False
        kuaishou_logger.info(_msg("🥹", "cookie 失效了，准备重新登录快手创作者平台"))
        result = await get_ks_cookie(account_file, qrcode_callback=qrcode_callback, headless=headless, cdp_url=cdp_url)
        return result if return_detail else result["success"]

    result = _build_login_result(True, "cookie_valid", "cookie有效", account_file)
    return result if return_detail else True


async def get_ks_cookie(
    account_file,
    qrcode_callback=None,
    headless: bool = LOCAL_CHROME_HEADLESS,
    poll_interval: int = 3,
    max_checks: int = 100,
    cdp_url: str | None = None,
):
    if headless:
        kuaishou_logger.info(_msg("🖼️", "快手登录将以无头模式运行，小人会输出终端二维码并保存本地二维码图片"))

    async with async_playwright() as playwright:
        if cdp_url:
            browser = await playwright.chromium.connect_over_cdp(cdp_url)
            context = browser.contexts[0] if browser.contexts else await browser.new_context()
            should_close_context = False
        else:
            if LOCAL_CHROME_PATH:
                browser = await playwright.chromium.launch(headless=headless, executable_path=LOCAL_CHROME_PATH)
            else:
                browser = await playwright.chromium.launch(headless=headless, channel="chromium")
            context = await browser.new_context()
            should_close_context = True
        context = await set_init_script(context)
        qrcode_path = None
        qrcode_info = None
        result = _build_login_result(False, "failed", "快手登录失败", account_file)
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_LOGIN_URL)
            kuaishou_logger.info(_msg("🧍", "请在浏览器里扫码登录快手，小人正在耐心等待"))

            qrcode_info = await _save_ks_qrcode(page, account_file, qrcode_callback=qrcode_callback)
            qrcode_path = Path(qrcode_info["image_path"])

            for _ in range(max_checks):
                if page.url.startswith(KUAISHOU_UPLOAD_URL) or await _is_ks_login_page_gone(page):
                    await context.storage_state(path=account_file)
                    if await cookie_auth(account_file):
                        kuaishou_logger.success(_msg("🥳", "快手扫码登录成功，小人开心收工"))
                        result = _build_login_result(True, "success", "快手扫码登录成功", account_file, qrcode_info, page.url)
                    else:
                        kuaishou_logger.error(_msg("😢", "快手扫码完成了，但 cookie 校验失败"))
                        result = _build_login_result(
                            False,
                            "cookie_invalid",
                            "快手扫码流程结束，但 cookie 校验失败",
                            account_file,
                            qrcode_info,
                            page.url,
                        )
                    return result

                if qrcode_info and await _is_ks_qrcode_expired(page):
                    kuaishou_logger.warning(_msg("😵", "二维码失效了，小人马上去刷新"))
                    refresh_button = page.locator("p.qrcode-refresh").first
                    if await refresh_button.count():
                        await refresh_button.click()
                        await asyncio.sleep(1)
                    qrcode_info = await _save_ks_qrcode(
                        page,
                        account_file,
                        qrcode_path,
                        qrcode_callback=qrcode_callback,
                    )
                    qrcode_path = Path(qrcode_info["image_path"])

                await asyncio.sleep(poll_interval)

            result = _build_login_result(
                False,
                "timeout",
                "等待快手扫码登录超时",
                account_file,
                qrcode_info,
                page.url,
            )
        except Exception as exc:
            result = _build_login_result(False, "failed", str(exc), account_file, current_url=page.url if "page" in locals() else "")
        finally:
            if remove_qrcode_file(qrcode_path):
                kuaishou_logger.info(_msg("🧹", f"临时二维码文件已清理: {qrcode_path}"))
            if not result["success"]:
                kuaishou_logger.error(_msg("😢", f"登录失败: {result['message']}"))
            if should_close_context:
                await context.close()
            await browser.close()

    return result


class KSBaseUploader(BaseVideoUploader):
    def __init__(
        self,
        publish_date: datetime | int,
        account_file,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
    ):
        self.publish_date = publish_date
        self.account_file = str(account_file)
        self.publish_strategy = publish_strategy
        self.debug = debug
        self.headless = headless
        self.local_executable_path = LOCAL_CHROME_PATH
        self.date_format = "%Y-%m-%d %H:%M"

    async def validate_base_args(self):
        if not os.path.exists(self.account_file):
            raise RuntimeError(f"cookie文件不存在，请先完成快手登录: {self.account_file}")
        if not await cookie_auth(self.account_file):
            raise RuntimeError(f"cookie文件已失效，请先完成快手登录: {self.account_file}")

        if self.publish_strategy is None:
            self.publish_strategy = (
                KUAISHOU_PUBLISH_STRATEGY_SCHEDULED
                if self.publish_date != 0
                else KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE
            )

        if self.publish_strategy not in {
            KUAISHOU_PUBLISH_STRATEGY_IMMEDIATE,
            KUAISHOU_PUBLISH_STRATEGY_SCHEDULED,
        }:
            raise ValueError(f"不支持的发布策略: {self.publish_strategy}")

        if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED:
            self.publish_date = self.validate_publish_date(self.publish_date)
        else:
            self.publish_date = 0

    async def set_schedule_time(self, page: Page, publish_date: datetime):
        kuaishou_logger.info(_msg("🕒", "小人准备设置定时发布时间"))
        publish_date_str = publish_date.strftime("%Y-%m-%d %H:%M:%S")

        # 1. 切换到"定时发布"radio (用文本匹配更稳)
        await page.locator('label.ant-radio-wrapper').filter(has_text="定时发布").click()
        await asyncio.sleep(2)

        # 2. 点击 picker 打开下拉面板
        await page.locator('input[placeholder="选择日期时间"]').click()
        await asyncio.sleep(1)

        # 3. 打字输入新时间（React 受控组件：原生 setter 设值会被 React 回滚——
        #    生产实测：日志报已设次日 19:30，后台实际落成上传当晚；另一次三条视频因沿用原生 setter 全部提前约 1 小时播出。必须用键盘事件走
        #    onChange，输完读回核对，读回不符就抛错中止，绝不发布。）
        date_input = page.locator('input[placeholder="选择日期时间"]')
        await date_input.click()
        await asyncio.sleep(1)
        await page.keyboard.press("Control+a")
        await page.keyboard.type(publish_date_str, delay=40)
        await asyncio.sleep(1)
        await page.keyboard.press("Enter")
        await asyncio.sleep(2)
        # 4. 读回核对（此前缺这一步，漂移静默发生）。
        #    生产实测曾因沿用原生 setter 而提前播出：输入框看着是 19:30，后台实际按发布时间+约 60 分钟
        #    播出。所以读回必须在面板关闭后做（面板开着读到的是未提交的
        #    键入文本），还要核对“定时发布”仍被选中；两次不符就抛错中止，
        #    绝不走到发布那一步。
        async def _read_back() -> str:
            await page.keyboard.press("Escape")  # 关掉 picker 面板再读
            await asyncio.sleep(0.5)
            return await page.evaluate(
                "() => { const i = document.querySelector('input[placeholder=\"选择日期时间\"]');"
                " return i ? i.value : ''; }"
            )

        async def _radio_checked() -> bool:
            return await page.evaluate(
                "() => { const labels = [...document.querySelectorAll('label.ant-radio-wrapper')];"
                " const l = labels.find(x => x.textContent.includes('定时发布'));"
                " return !!l && !!l.querySelector('.ant-radio-checked'); }"
            )

        actual = await _read_back()
        radio_ok = await _radio_checked()
        if actual[:16] != publish_date_str[:16] or not radio_ok:
            kuaishou_logger.error(
                f"❌ 定时时间未落盘：目标 {publish_date_str}，读回 {actual}，"
                f"定时发布选中={radio_ok}，再试一次打字输入"
            )
            await date_input.click()
            await asyncio.sleep(1)
            await page.keyboard.press("Control+a")
            await page.keyboard.press("Delete")
            await page.keyboard.type(publish_date_str, delay=40)
            await asyncio.sleep(1)
            await page.keyboard.press("Enter")
            await asyncio.sleep(2)
            actual = await _read_back()
            radio_ok = await _radio_checked()
        if actual[:16] != publish_date_str[:16] or not radio_ok:
            raise RuntimeError(
                f"❌ 定时时间两次都未落盘：目标 {publish_date_str}，读回 {actual}，"
                f"定时发布选中={radio_ok}；已中止上传，未发布"
            )
        kuaishou_logger.info(f"✅ 定时发布时间已设置并读回核对：{actual}")

    async def select_bgm_ks(self, page: Page, candidates=None) -> str:
        """快手图文发表页选配乐（2026-12-07 探路实测的抽屉流程）。

        点「添加音乐」开右侧「选择音乐」抽屉 → 搜曲名 → 按曲名+歌手找到
        目标行 → 点行内的「添加」按钮 → 关抽屉 → 回发表页校验音乐区已
        显示曲名且“作品未添加音乐”提示消失。
        注意（2026-12-07 调试实测）：点行本身只会试听播放；抽屉里没有
        「确定」键（唯一的「确定」是页面上一个隐藏 el-dialog 的，跟选曲
        无关）；每行真正的选中控件是行尾的「添加」按钮（_button-primary）。
        按 candidates 顺序试（默认 KS_NOTE_BGM_CANDIDATES）：首选失败才用备选；全部搜不到/
        选不上就 raise RuntimeError 中止上传，绝不无配乐发。成功返回选中的
        完整曲名。只供 KSNote 图文路调用。
        """
        # 1. 点「添加音乐」开抽屉（探路 r7 实测的选择器：[class*=_button_] 且
        #    innerText 含「添加音乐」，优先精确匹配，去重后取最后一个）。
        clicked = await page.evaluate(
            """() => {
              const btns = Array.from(document.querySelectorAll('[class*=_button_]'))
                .filter(e => (e.innerText||'').includes('添加音乐'));
              if (!btns.length) return 'none';
              const target = btns.find(e => (e.innerText||'').trim().replace(/\\+/g,'').trim() === '添加音乐')
                || btns[btns.length - 1];
              target.scrollIntoView({block: 'center'});
              target.click();
              return (target.innerText||'').trim();
            }"""
        )
        if clicked == "none":
            raise RuntimeError("快手图文配乐：发表页找不到「添加音乐」按钮，已中止上传，未发布")
        kuaishou_logger.info(_msg("🎵", f"小人点了「添加音乐」({clicked})，正在开选曲抽屉"))
        search_input = page.locator('input[placeholder="搜索音乐"]')
        await search_input.wait_for(state="visible", timeout=15000)
        await asyncio.sleep(1)

        for term, full_title, singer in (candidates or KS_NOTE_BGM_CANDIDATES):
            try:
                await search_input.fill(term)
                await search_input.press("Enter")
                await asyncio.sleep(4)
                # 2. 按曲名+歌手找到目标行。行尾的「添加」按钮平时不在渲染态
                #    （DOM 里有 21 个，innerText 全空；只有 hover 该行后才显示，
                #    2026-12-07 调试实测）：先真鼠标移到行中央 hover，再找按钮。
                row_box = await page.evaluate(
                    """(args) => {
                      const [title, singer] = args;
                      const norm = s => (s||'').replace(/（/g,'(').replace(/）/g,')');
                      const t = norm(title), sg = norm(singer);
                      const drawer = document.querySelector('.ant-drawer-content-wrapper') || document.body;
                      const els = Array.from(drawer.querySelectorAll('*'))
                        .filter(e => norm(e.innerText||'').includes(t) && norm(e.innerText||'').includes(sg));
                      if (!els.length) return null;
                      els.sort((a, b) => (a.innerText.length - b.innerText.length));
                      const r = els[0].getBoundingClientRect();
                      return {x: r.x + r.width / 2, y: r.y + r.height / 2};
                    }""",
                    [full_title, singer],
                )
                if not row_box:
                    kuaishou_logger.warning(_msg(
                        "🎵", f"配乐「{full_title}」({singer})搜索无结果，试下一首"))
                    await search_input.fill("")
                    await asyncio.sleep(1)
                    continue
                await page.mouse.move(row_box["x"], row_box["y"])
                await asyncio.sleep(1.5)
                # hover 后在行祖先内按 textContent 找「添加」（innerText 在未
                # 渲染态下是空的）；若 hover 没唤出来，再补发 mouseover 事件。
                add_result = await page.evaluate(
                    """(args) => {
                      const [title, singer] = args;
                      const norm = s => (s||'').replace(/（/g,'(').replace(/）/g,')');
                      const t = norm(title), sg = norm(singer);
                      const drawer = document.querySelector('.ant-drawer-content-wrapper') || document.body;
                      const els = Array.from(drawer.querySelectorAll('*'))
                        .filter(e => norm(e.innerText||'').includes(t) && norm(e.innerText||'').includes(sg));
                      if (!els.length) return 'not-found';
                      els.sort((a, b) => (a.innerText.length - b.innerText.length));
                      // 「添加」有三层嵌套（span > _button div > 内层 div），必须点最内
                      // 层那一个：点外层 span 只会冒泡到行，触发试听播放，加不上音乐
                      // （2026-12-07 调试实测：点 span 后行变 00:00/03:19 试听态，
                      // 发表页仍提示“作品未添加音乐”）。取可见且最深的那个。
                      const depth = e => { let d = 0, n = e; while (n.parentElement) { d++; n = n.parentElement; } return d; };
                      let node = els[0];
                      for (let i = 0; i < 6 && node; i++) {
                        const cands = Array.from(node.querySelectorAll('*'))
                          .filter(e => (e.textContent||'').trim() === '添加')
                          .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
                        cands.sort((a, b) => depth(b) - depth(a));
                        const addBtn = cands[0];
                        if (addBtn) {
                          addBtn.scrollIntoView({block: 'center'});
                          addBtn.click();
                          return 'added';
                        }
                        node = node.parentElement;
                      }
                      return 'no-add-button';
                    }""",
                    [full_title, singer],
                )
                if add_result == "not-found":
                    kuaishou_logger.warning(_msg(
                        "🎵", f"配乐「{full_title}」({singer})hover 后行找不到了，试下一首"))
                    await search_input.fill("")
                    await asyncio.sleep(1)
                    continue
                if add_result != "added":
                    # 补发 hover 事件再试一次（真鼠标 hover 有时没唤出按钮）
                    await page.evaluate(
                        """(args) => {
                          const [title, singer] = args;
                          const norm = s => (s||'').replace(/（/g,'(').replace(/）/g,')');
                          const t = norm(title), sg = norm(singer);
                          const drawer = document.querySelector('.ant-drawer-content-wrapper') || document.body;
                          const els = Array.from(drawer.querySelectorAll('*'))
                            .filter(e => norm(e.innerText||'').includes(t) && norm(e.innerText||'').includes(sg));
                          if (!els.length) return;
                          els.sort((a, b) => (a.innerText.length - b.innerText.length));
                          const row = els[0];
                          row.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
                          row.dispatchEvent(new MouseEvent('mouseenter', {bubbles: false}));
                        }""",
                        [full_title, singer],
                    )
                    await asyncio.sleep(1.5)
                    add_result = await page.evaluate(
                        """(args) => {
                          const [title, singer] = args;
                          const norm = s => (s||'').replace(/（/g,'(').replace(/）/g,')');
                          const t = norm(title), sg = norm(singer);
                          const drawer = document.querySelector('.ant-drawer-content-wrapper') || document.body;
                          const els = Array.from(drawer.querySelectorAll('*'))
                            .filter(e => norm(e.innerText||'').includes(t) && norm(e.innerText||'').includes(sg));
                          if (!els.length) return 'not-found';
                          els.sort((a, b) => (a.innerText.length - b.innerText.length));
                          const depth2 = e => { let d = 0, n = e; while (n.parentElement) { d++; n = n.parentElement; } return d; };
                          let node = els[0];
                          for (let i = 0; i < 6 && node; i++) {
                            const cands = Array.from(node.querySelectorAll('*'))
                              .filter(e => (e.textContent||'').trim() === '添加')
                              .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0; });
                            cands.sort((a, b) => depth2(b) - depth2(a));
                            const addBtn = cands[0];
                            if (addBtn) { addBtn.click(); return 'added'; }
                            node = node.parentElement;
                          }
                          return 'no-add-button';
                        }""",
                        [full_title, singer],
                    )
                if add_result != "added":
                    kuaishou_logger.warning(_msg(
                        "🎵", f"配乐「{full_title}」找到了行但 hover 后仍无「添加」按钮({add_result})，试下一首"))
                    await search_input.fill("")
                    await asyncio.sleep(1)
                    continue
                await asyncio.sleep(2)
                # 3. 关抽屉（点「添加」后抽屉可能还开着；先点右上角 X，不行再 Esc），
                #    再校验——抽屉开着时曲名也在 body 文本里，校验必须在抽屉关后做。
                try:
                    close_btn = page.locator(".ant-drawer-close").first
                    if await close_btn.count() and await close_btn.is_visible():
                        await close_btn.click(timeout=5000)
                except Exception:
                    pass
                try:
                    await page.locator(".ant-drawer-content-wrapper").wait_for(
                        state="hidden", timeout=5000)
                except Exception:
                    try:
                        await page.keyboard.press("Escape")
                    except Exception:
                        pass
                    await asyncio.sleep(1)
                await asyncio.sleep(1)
                # 4. 回发表页校验：音乐区已显示曲名，且“作品未添加音乐”提示消失。
                body_text = await page.evaluate("() => document.body.innerText")
                body_norm = _norm_parens(body_text)
                if _norm_parens(full_title) in body_norm and "作品未添加音乐" not in body_text:
                    kuaishou_logger.success(_msg(
                        "🥳", f"图文配乐已选：{full_title}（{singer}）"))
                    return full_title
                kuaishou_logger.warning(_msg(
                    "🎵", f"点了「添加」但发表页未显示「{full_title}」（或仍提示未添加音乐），试下一首"))
                # 抽屉可能还开着（上一步没关掉），先关掉再搜下一首
                try:
                    await page.keyboard.press("Escape")
                    await asyncio.sleep(1)
                except Exception:
                    pass
                try:
                    await search_input.fill("")
                except Exception:
                    pass
            except Exception as exc:
                kuaishou_logger.warning(_msg(
                    "🎵", f"选配乐「{full_title}」时出错：{exc}，试下一首"))
                try:
                    await page.keyboard.press("Escape")
                    await asyncio.sleep(1)
                except Exception:
                    pass
                try:
                    await search_input.fill("")
                except Exception:
                    pass
                continue
        tried = "、".join(
            f"「{title}」" for _term, title, _singer
            in (candidates or KS_NOTE_BGM_CANDIDATES))
        raise RuntimeError(
            f"快手图文配乐：候选 {tried} 都搜不到/选不上，"
            "已中止上传，未发布（无配乐不发；可用 --bgm 换曲或 --bgm none 跳过）")

    async def select_product_ks(self, page: Page, product_name: str) -> str:
        """快手发布页挂购物车：作者服务 → 关联商品 → 按准确商品名搜索选中。

        2026-12-08 非提交探查实测（ks_product_probe.py、probe2~7；证据在
        本地探查脚本）：
        - 作者服务行是两个并排 Ant Select：第一个选服务类型（选项：关联商品/
          关联推广任务/关联变现任务/关联小程序/招聘人才），第二个是商品选择框
          （show-search，placeholder「关联商品获得更多收入」）。
        - 商品框是远程搜索：打字后下拉返回 label=商品全名、文本=全名+￥价的
          选项；搜不存在的商品名时下拉 0 个商品选项（负对照已验证）。
        - 服务类型下拉的旧选项会残留在 DOM 里但不可见——匹配时必须只看可
          见选项，否则会误命中。
        逐字匹配是硬门：只点 label 与给定名字逐字相等的选项；点选后断言选择
        框已选项文本与给定名字逐字一致；找不到/不一致/找不到作者服务区块，
        一律抛错中止，绝不无车发布。
        每日挂车配额：网页端数不出当天已挂车数（photo/list 行数据无商品字
        段），批量前须由操作人在 App/创作者后台先数当天已挂数，满了停；
        本函数只在页面出现上限类文案时中止（文案为尽力匹配，未必穷尽）。
        product_name 为空时直接返回 ""（不给 --product 的老调用全程跳过）。
        """
        if not product_name or not str(product_name).strip():
            return ""
        product_name = str(product_name).strip()

        # 1. 服务类型选「关联商品」（已是该值时跳过）。
        item = page.locator('label:text-is("作者服务")').locator(
            "xpath=ancestor::div[contains(@class,'_edit-form-item')][1]")
        if await item.count() == 0:
            raise RuntimeError(
                "快手挂车：发布页找不到「作者服务」区块（疑似页面改版），已中止上传，未发布")
        selects = item.locator("div.ant-select")
        if await selects.count() < 2:
            raise RuntimeError(
                "快手挂车：作者服务行不是两个下拉框（疑似页面改版），已中止上传，未发布")
        service_sel = selects.nth(0)
        cur = service_sel.locator(".ant-select-selection-item")
        cur_text = (await cur.first.inner_text()).strip() if await cur.count() else ""
        if cur_text != "关联商品":
            await service_sel.locator(".ant-select-selector").click(timeout=8000)
            await asyncio.sleep(1.5)
            opt = page.locator('div.ant-select-item-option[label="关联商品"]')
            if await opt.count() == 0:
                raise RuntimeError(
                    "快手挂车：服务类型下拉里没有「关联商品」选项，已中止上传，未发布")
            await opt.first.click(timeout=8000)
            await asyncio.sleep(2)
        kuaishou_logger.info(_msg("🛒", "服务类型已选「关联商品」，正在搜商品"))

        # 2. 商品框打字搜商品名（键盘打字走 onChange，远程搜索）。
        prod_sel = selects.nth(1)
        await prod_sel.locator(".ant-select-selector").click(timeout=8000)
        await asyncio.sleep(1)
        await page.keyboard.type(product_name, delay=50)
        # 等远程搜索回包：轮询可见选项，最多 10 秒。
        exact = None
        for _ in range(5):
            await asyncio.sleep(2)
            options = page.locator("div.ant-select-item-option")
            n = await options.count()
            for i in range(n):
                o = options.nth(i)
                if not await o.is_visible():
                    continue
                label = await o.get_attribute("label")
                if label is not None and label.strip() == product_name:
                    exact = o
                    break
            if exact is not None:
                break
        if exact is None:
            raise RuntimeError(
                f"快手挂车：商品「{product_name}」在选择框里搜不到逐字一致的选项"
                "（名字与小店 listing 差字/同音字，或商品未上架），已中止上传，未发布")
        await exact.click(timeout=8000)
        await asyncio.sleep(2)

        # 3. 提交前断言：表单已选项文本必须与给定名字逐字一致。
        sel = prod_sel.locator(".ant-select-selection-item")
        if await sel.count() == 0:
            raise RuntimeError(
                f"快手挂车：点了商品「{product_name}」后选择框无已选项，已中止上传，未发布")
        shown = (await sel.first.inner_text()).strip()
        if shown != product_name:
            raise RuntimeError(
                f"快手挂车：表单商品名与给定名字不一致（表单「{shown}」≠ 给定"
                f"「{product_name}」），已中止上传，未发布")
        body_text = await page.evaluate("() => document.body.innerText")
        for flag in ("已达上限", "数量已达上限", "今日可关联已达上限", "超出当日上限"):
            if flag in body_text:
                raise RuntimeError(
                    f"快手挂车：页面提示配额已满（{flag}），已中止上传，未发布")
        kuaishou_logger.success(_msg("🥳", f"已关联商品：{product_name}"))
        return product_name

    async def close_guide_overlay(self, page: Page) -> bool:
        """关闭快手创作者平台的 Joyride 引导遮罩。

        Joyride 有两个关键元素：
        1. tooltip (alertdialog) — 引导提示框，有关闭按钮
        2. spotlight (react-joyride__spotlight) — 聚光灯遮罩层，拦截点击事件
        两者可能独立存在。必须都关掉才能正常操作页面。
        """
        closed = False

        # 方式1：点击 tooltip 的关闭/跳过按钮
        joyride_tooltip = page.locator('div[id^="react-joyride-step"] div[role="alertdialog"]')
        if await joyride_tooltip.count() > 0 and await joyride_tooltip.first.is_visible():
            print("检测到 Joyride 引导遮罩，正在关闭...")
            # 尝试多种关闭按钮 selector
            close_selectors = [
                '[aria-label="Skip"], [data-action="skip"], button[title="Skip"]',
                'button:text("跳过")',
                'button:text("我知道了")',
                'button:text("关闭")',
                'button:text("下一步")',  # 有时需要多步跳过
            ]
            for sel in close_selectors:
                btn = page.locator('div[role="alertdialog"]').locator(sel)
                if await btn.count() > 0:
                    await btn.first.click(force=True)
                    await asyncio.sleep(0.5)
                    break
            closed = True

        # 方式2：直接移除 Joyride portal（兜底，确保 spotlight 不再拦截）
        joyride_portal = page.locator('div#react-joyride-portal')
        if await joyride_portal.count() > 0:
            try:
                await page.evaluate("document.getElementById('react-joyride-portal')?.remove()")
                print("✅ 已移除 Joyride portal 遮罩")
                closed = True
            except Exception:
                pass

        # 方式3：移除 spotlight 元素
        spotlight = page.locator('div.react-joyride__spotlight')
        if await spotlight.count() > 0:
            try:
                await page.evaluate("document.querySelectorAll('.react-joyride__spotlight').forEach(e => e.remove())")
                print("✅ 已移除 Joyride spotlight")
                closed = True
            except Exception:
                pass

        if not closed:
            print("未检测到 Joyride 遮罩，继续执行")
        else:
            await asyncio.sleep(0.5)


class KSVideo(KSBaseUploader):
    def __init__(
        self,
        title,
        file_path,
        tags,
        publish_date: datetime | int,
        account_file,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        thumbnail_path=None,
        desc: str | None = None,
        collection_name: str | None = None,
        product_name: str | None = None,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
        )
        self.title = title
        self.file_path = file_path
        self.tags = tags or []
        self.thumbnail_path = thumbnail_path
        self.desc = desc or ""
        self.collection_name = collection_name
        # 挂车商品准确名（须与小店 listing 逐字一致）；为空则不挂车。
        self.product_name = (product_name or "").strip() or None
        # 配乐候选：None=默认候选，[]=不选配乐（--bgm none），或解析后的列表。
        self.bgm_candidates = parse_bgm_candidates(bgm) if bgm is not None else None

    async def apply_collection(self, page: Page) -> None:
        """在发布表单页选择"加入合集"下拉框（Ant Design Select，label 属性=合集名）。

        锚点用 label 文字"加入合集"精确定位紧邻的 ant-select 容器，避免误选页面上
        其它下拉框（服务类型/关联热点/作者声明/添加地点，同页面还有好几个 ant-select）。
        找不到匹配名字的合集选项时按 Escape 收起下拉，保持未选状态直接发布（界面允许留空，
        不阻断主发布流程）。
        """
        if not self.collection_name:
            return
        try:
            trigger = page.locator(
                'label:text-is("加入合集")'
            ).locator("xpath=following-sibling::div[contains(@class,'ant-select')]").first
            if await trigger.count() == 0:
                kuaishou_logger.warning(_msg("😵", "未找到\"加入合集\"下拉框，跳过归集"))
                return
            await trigger.locator(".ant-select-selector").click(timeout=8000)
            await page.wait_for_timeout(800)

            option = page.locator(f'div.ant-select-item-option[label="{self.collection_name}"]')
            if await option.count() == 0:
                kuaishou_logger.warning(
                    _msg("😵", f"合集下拉框未找到「{self.collection_name}」，跳过归集，保持未选状态")
                )
                await page.keyboard.press("Escape")
                await page.wait_for_timeout(300)
                return

            await option.first.click(timeout=8000)
            await page.wait_for_timeout(500)
            kuaishou_logger.success(_msg("🥳", f"已选择合集：{self.collection_name}"))
        except Exception as exc:
            kuaishou_logger.warning(_msg("😵", f"选择合集失败，跳过归集继续发布: {exc}"))
            try:
                await page.keyboard.press("Escape")
            except Exception:
                pass

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.title or not str(self.title).strip():
            raise ValueError("快手视频上传时，title 是必须的")
        self.file_path = str(self.validate_video_file(self.file_path))
        if self.thumbnail_path:
            self.thumbnail_path = str(self.validate_image_file(self.thumbnail_path))

    async def handle_upload_error(self, page: Page):
        kuaishou_logger.warning(_msg("😵", "视频上传摔了一跤，小人马上重新上传"))
        await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.file_path)

    async def set_thumbnail(self, page: Page):
        if not self.thumbnail_path:
            return

        kuaishou_logger.info(_msg("🖼️", "小人准备设置封面"))

        cover_label = page.locator("span").filter(has_text="封面设置")
        await cover_label.wait_for(state="visible", timeout=30000)
        await cover_label.locator("xpath=../following-sibling::div[1]").locator('div').nth(0).click()

        modal = page.locator('div[role="document"].ant-modal')
        await modal.wait_for(state="visible", timeout=30000)

        upload_cover_tab = modal.get_by_text("上传封面", exact=True)
        await upload_cover_tab.wait_for(state="visible", timeout=10000)
        await upload_cover_tab.click()

        file_input = modal.locator('input[type="file"]')
        await file_input.wait_for(state="attached", timeout=30000)
        await file_input.set_input_files(self.thumbnail_path)
        await asyncio.sleep(1)

        confirm_button = modal.get_by_role("button", name="确认", exact=True)
        await confirm_button.wait_for(state="visible", timeout=10000)
        await confirm_button.click()

        await modal.wait_for(state="hidden", timeout=30000)
        kuaishou_logger.success(_msg("🥳", "封面已经设置完成"))

    async def upload(self, playwright: Playwright) -> None:
        kuaishou_logger.info(_msg("🧍", "小人先检查 cookie、视频文件、封面和发布时间"))
        await self.validate_upload_args()
        kuaishou_logger.info(_msg("🥳", "上传前检查通过"))

        if self.local_executable_path:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path,
            )
        else:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                channel="chromium",
            )
        context = await browser.new_context(storage_state=self.account_file)
        context = await set_init_script(context)

        upload_success = False
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL, timeout=90000, wait_until="domcontentloaded")
            kuaishou_logger.info(_msg("🏃", f"小人开始搬运视频: {self.title}.mp4"))
            kuaishou_logger.info(_msg("🧭", "小人正在赶往快手上传主页"))
            await page.wait_for_url(KUAISHOU_UPLOAD_URL_PATTERN)

            upload_button = page.locator("button[class^='_upload-btn']")
            await upload_button.wait_for(state="visible", timeout=60000)

            async with page.expect_file_chooser() as fc_info:
                await upload_button.click()
            file_chooser = await fc_info.value
            await file_chooser.set_files(self.file_path)

            await asyncio.sleep(2)

            know_button = page.locator('button[type="button"] span:text("我知道了")').first
            try:
                if await know_button.count() and await know_button.is_visible():
                    await know_button.click()
            except Exception:
                pass

            await self.close_guide_overlay(page)

            kuaishou_logger.info(_msg("✍️", "小人开始填描述和话题"))
            # 再次检查并关闭 Joyride（可能在文件上传后才弹出）
            await self.close_guide_overlay(page)
            await _focus_desc_editor(page)
            await page.keyboard.press("Backspace")
            await page.keyboard.press("Control+KeyA")
            await page.keyboard.press("Delete")
            await page.keyboard.type(self.desc or self.title)
            await page.keyboard.press("Enter")

            for index, tag in enumerate(self.tags[:4], start=1):
                kuaishou_logger.info(_msg("🏷️", f"小人正在添加第 {index} 个话题: #{tag}"))
                await page.keyboard.type(f"#{tag} ")
                await asyncio.sleep(2)

            loop = asyncio.get_running_loop()
            upload_deadline = loop.time() + KUAISHOU_UPLOAD_TIMEOUT_SECONDS
            retry_count = 0
            while loop.time() < upload_deadline:
                try:
                    number = await page.locator("text=上传中").count()
                    if number == 0:
                        kuaishou_logger.success(_msg("🥳", "视频已经传完啦"))
                        break

                    if retry_count % 5 == 0:
                        kuaishou_logger.info(_msg("🏃", "小人正在努力上传视频"))

                    if await page.locator("text=上传失败").count():
                        await self.handle_upload_error(page)

                    await asyncio.sleep(2)
                except Exception as exc:
                    kuaishou_logger.warning(_msg("😵", f"检查上传状态时出错，小人继续重试: {exc}"))
                    await asyncio.sleep(2)
                retry_count += 1
            else:
                raise TimeoutError(
                    f"等待快手视频上传完成超时（>{KUAISHOU_UPLOAD_TIMEOUT_SECONDS}秒），已停止发布"
                )

            # Wait for Kuaishou's post-upload detection ("检测中xx%") to finish.
            # The publish button stays disabled while detection is stuck at 99%.
            detect_deadline = loop.time() + 180
            while loop.time() < detect_deadline:
                try:
                    txt = await page.evaluate("() => document.body.innerText")
                    m = None
                    import re as _re
                    m = _re.search(r"检测中(\d+)%", txt)
                    if not m:
                        kuaishou_logger.success(_msg("🥳", "检测已完成（无检测中字样），准备发布"))
                        break
                    pct = int(m.group(1))
                    if pct >= 100:
                        kuaishou_logger.success(_msg("🥳", "检测已到 100%，准备发布"))
                        break
                    kuaishou_logger.info(_msg("⏳", f"检测进行中 {pct}%，等待..."))
                except Exception as exc:
                    kuaishou_logger.warning(_msg("😵", f"读取检测进度出错: {exc}"))
                await asyncio.sleep(5)
            else:
                kuaishou_logger.warning(_msg("😵", "检测 180 秒未完成，仍尝试发布（按钮可能仍禁用）"))

            await self.set_thumbnail(page)

            await self.apply_collection(page)

            if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
                await self.set_schedule_time(page, self.publish_date)

            # 挂车（需求：发布时直接挂车）：选配乐后、点发布前；
            # 视频无配乐步，放在定时后、发布循环前。找不到/不匹配就抛错中止，
            # 绝不无车发布。
            if self.product_name:
                await self.select_product_ks(page, self.product_name)

            last_publish_error = None
            for attempt in range(1, KUAISHOU_PUBLISH_ATTEMPTS + 1):
                try:
                    # Joyride tour can re-appear after upload and block the publish click.
                    await self.close_guide_overlay(page)
                    await page.evaluate("document.getElementById('react-joyride-portal')?.remove()")
                    await page.evaluate("document.querySelectorAll('.react-joyride__spotlight').forEach(e => e.remove())")
                    confirmed = await _click_visible_publish_confirm(page)
                    if not confirmed:
                        # Click the real button div (._button-primary), NOT the inner text div.
                        # get_by_text("发布") returns the inner <div>发布</div> which has no handler.
                        publish_button = page.locator("div[class*='_edit-section-btns'] div[class*='_button-primary']").first
                        if await publish_button.count() == 0:
                            raise RuntimeError("未找到快手发布按钮")
                        # Joyride overlay intercepts pointer events; remove it and force-click.
                        await page.evaluate("document.getElementById('react-joyride-portal')?.remove()")
                        await page.evaluate("document.querySelectorAll('.react-joyride__spotlight, .react-joyride__overlay').forEach(e => e.remove())")
                        # Real mouse click at the button centre (React may ignore synthetic clicks),
                        # then a JS-dispatched click as a fallback.
                        try:
                            box = await publish_button.bounding_box()
                            if box:
                                await page.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
                            else:
                                await publish_button.click(force=True)
                        except Exception:
                            await publish_button.click(force=True)
                        await page.evaluate(
                            '(() => { const b = document.querySelector("div[class*=\'_edit-section-btns\'] div[class*=\'_button-primary\']"); if (b) b.dispatchEvent(new MouseEvent(\'click\', {bubbles: true, cancelable: true, view: window})); })()'
                        )

                    await asyncio.sleep(1)
                    await _click_visible_publish_confirm(page)

                    await page.wait_for_url(KUAISHOU_MANAGE_URL_PATTERN, timeout=60000)
                    kuaishou_logger.success(_msg("🥳", "视频发布成功，小人开心收工"))
                    break
                except Exception as exc:
                    last_publish_error = exc
                    kuaishou_logger.info(_msg(
                        "🏃", f"小人正在冲刺发布视频（{attempt}/{KUAISHOU_PUBLISH_ATTEMPTS}）: {exc}"
                    ))
                    # Always dump diagnostics on publish failure.
                    try:
                        dbg = Path("debug/ks_publish_fail")
                        dbg.mkdir(parents=True, exist_ok=True)
                        await page.screenshot(path=str(dbg / f"attempt{attempt}.png"), full_page=True)
                        html = await page.content()
                        (dbg / f"attempt{attempt}.html").write_text(html)
                        txt = await page.evaluate("() => document.body.innerText")
                        (dbg / f"attempt{attempt}.txt").write_text(txt)
                        (dbg / f"attempt{attempt}.url").write_text(page.url)
                        modal = page.locator("div.ant-modal-confirm-centered:visible").first
                        (dbg / f"attempt{attempt}.modal").write_text(f"modal_count={await modal.count()} modal_text={(await modal.inner_text())[:500] if await modal.count() else ''}")
                    except Exception as dbg_exc:
                        kuaishou_logger.warning(_msg("😵", f"保存发布失败诊断时出错: {dbg_exc}"))
                    if self.debug:
                        await page.screenshot(full_page=True)
                    await asyncio.sleep(1)
            else:
                raise RuntimeError(
                    f"快手发布连续失败 {KUAISHOU_PUBLISH_ATTEMPTS} 次，已停止重试: {last_publish_error}"
                )

            upload_success = True
        finally:
            if upload_success:
                await context.storage_state(path=self.account_file)
                kuaishou_logger.success(_msg("🥳", "cookie 更新完毕"))
                await asyncio.sleep(2)
            await context.close()
            await browser.close()

    async def main(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)


class KSNote(KSBaseUploader):
    def __init__(
        self,
        image_paths,
        note,
        tags,
        publish_date: datetime | int,
        account_file,
        title: str | None = None,
        publish_strategy: str | None = None,
        debug: bool = DEBUG_MODE,
        headless: bool = LOCAL_CHROME_HEADLESS,
        product_name: str | None = None,
        bgm=None,
    ):
        super().__init__(
            publish_date=publish_date,
            account_file=account_file,
            publish_strategy=publish_strategy,
            debug=debug,
            headless=headless,
        )
        self.image_paths = image_paths
        self.note = note or ""
        self.title = title or (self.note[:20] if self.note else "")
        self.tags = tags or []
        self.selected_bgm = None  # select_bgm_ks 选中后填完整曲名
        # 挂车商品准确名（须与小店 listing 逐字一致）；为空则不挂车。
        self.product_name = (product_name or "").strip() or None
        # 配乐候选：None=默认候选，[]=不选配乐（--bgm none），或解析后的列表。
        self.bgm_candidates = parse_bgm_candidates(bgm) if bgm is not None else None

    async def validate_upload_args(self):
        await self.validate_base_args()
        if not self.title or not str(self.title).strip():
            raise ValueError("快手图文上传时，title 是必须的")
        if not self.image_paths:
            raise ValueError("快手图文上传时，图片是必须的")

        if isinstance(self.image_paths, (str, Path)):
            self.image_paths = [self.image_paths]

        normalized_image_paths = []
        for image_path in self.image_paths:
            normalized_image_paths.append(str(self.validate_image_file(image_path)))
        self.image_paths = normalized_image_paths

    async def upload_note_content(self, page: Page) -> None:
        kuaishou_logger.info(_msg("🏃", f"小人开始搬运图文，共 {len(self.image_paths)} 张图片"))
        kuaishou_logger.info(_msg("🔀", "小人正在切换到图文发布"))
        # 快手发布页经慢网络加载慢，tab 渲染出来要一阵子；先等它可见再点，30 秒默认超时不够用。
        _ks_note_tab = page.locator('div[role="tablist"] div[role="tab"]:has-text("图文")')
        await _ks_note_tab.wait_for(state="visible", timeout=300000)
        await _ks_note_tab.click(timeout=120000)
        await page.wait_for_timeout(1000)

        kuaishou_logger.info(_msg("📤", "小人正在上传图片"))
        upload_button = page.locator("button[class^='_upload-btn']").filter(has_text="上传图片")
        await upload_button.wait_for(state="visible", timeout=60000)

        async with page.expect_file_chooser() as fc_info:
            await upload_button.click()
        file_chooser = await fc_info.value
        await file_chooser.set_files(self.image_paths)

        know_button = page.locator('button[type="button"] span:text("我知道了")').first
        try:
            if await know_button.count() and await know_button.is_visible():
                await know_button.click()
        except Exception:
            pass

        await self.close_guide_overlay(page)

        kuaishou_logger.info(_msg("✍️", "小人开始填写图文内容和话题"))
        await _focus_desc_editor(page)
        await page.keyboard.press("Backspace")
        await page.keyboard.press("Control+KeyA")
        await page.keyboard.press("Delete")
        await page.keyboard.type(self.note)
        await page.keyboard.press("Enter")

        for index, tag in enumerate(self.tags[:4], start=1):
            kuaishou_logger.info(_msg("🏷️", f"小人正在添加第 {index} 个话题: #{tag}"))
            await page.keyboard.type(f"#{tag} ")
            await asyncio.sleep(2)

        max_retries = 60
        retry_count = 0
        while retry_count < max_retries:
            try:
                number = await page.locator("text=上传中").count()
                if number == 0:
                    kuaishou_logger.success(_msg("🥳", "图文素材已经传完啦"))
                    break

                if retry_count % 5 == 0:
                    kuaishou_logger.info(_msg("🏃", "小人正在努力上传图文素材"))

                if await page.locator("text=上传失败").count():
                    kuaishou_logger.warning(_msg("😵", "图文素材上传摔了一跤，小人马上重新上传"))
                    await page.locator('div.progress-div [class^="upload-btn-input"]').set_input_files(self.image_paths)

                await asyncio.sleep(2)
            except Exception as exc:
                kuaishou_logger.warning(_msg("😵", f"检查图文上传状态时出错，小人继续重试: {exc}"))
                await asyncio.sleep(2)
            retry_count += 1

        if retry_count == max_retries:
            kuaishou_logger.warning(_msg("😵", "超过最大重试次数，图文上传可能未完成"))

        # 配乐：图片传完、表单展开后选曲；候选全部选不上时 select_bgm_ks
        # 抛错中止，绝不无配乐发。--bgm none 时跳过（bgm_candidates=[]）。
        if self.bgm_candidates != []:
            self.selected_bgm = await self.select_bgm_ks(page, self.bgm_candidates)

        if self.publish_strategy == KUAISHOU_PUBLISH_STRATEGY_SCHEDULED and self.publish_date != 0:
            await self.set_schedule_time(page, self.publish_date)

        # 挂车（需求：发布时直接挂车）：选配乐后、点发布前。
        # 找不到/不匹配就抛错中止，绝不无车发布。
        if self.product_name:
            await self.select_product_ks(page, self.product_name)

        while True:
            try:
                publish_button = page.get_by_text("发布", exact=True)
                if await publish_button.count() > 0:
                    await publish_button.click()

                await asyncio.sleep(1)
                confirm_button = page.get_by_text("确认发布")
                if await confirm_button.count() > 0:
                    await confirm_button.click()

                await page.wait_for_url(KUAISHOU_MANAGE_URL_PATTERN, timeout=60000)
                kuaishou_logger.success(_msg("🥳", "图文发布成功，小人开心收工"))
                break
            except Exception as exc:
                kuaishou_logger.info(_msg("🏃", f"小人正在冲刺发布图文: {exc}"))
                if self.debug:
                    await page.screenshot(full_page=True)
                await asyncio.sleep(1)

    async def upload(self, playwright: Playwright) -> None:
        kuaishou_logger.info(_msg("🧍", "小人先检查 cookie、图片和发布时间"))
        await self.validate_upload_args()
        kuaishou_logger.info(_msg("🥳", "图文上传前检查通过"))

        if self.local_executable_path:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                executable_path=self.local_executable_path,
            )
        else:
            browser = await playwright.chromium.launch(
                headless=self.headless,
                channel="chromium",
            )
        context = await browser.new_context(storage_state=self.account_file)
        context = await set_init_script(context)

        upload_success = False
        try:
            page = await context.new_page()
            await page.goto(KUAISHOU_UPLOAD_URL, timeout=90000, wait_until="domcontentloaded")
            kuaishou_logger.info(_msg("🧭", "小人正在赶往快手图文发布页"))
            await page.wait_for_url(KUAISHOU_UPLOAD_URL_PATTERN)

            await self.upload_note_content(page)
            upload_success = True
        finally:
            if upload_success:
                await context.storage_state(path=self.account_file)
                kuaishou_logger.success(_msg("🥳", "cookie 更新完毕"))
                await asyncio.sleep(2)
            await context.close()
            await browser.close()

    async def main(self):
        async with async_playwright() as playwright:
            await self.upload(playwright)

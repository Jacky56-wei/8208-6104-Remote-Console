# -*- coding: utf-8 -*-
"""測試主機重開（PS_ON# USB 繼電器）。

2026-12-04 使用者：「你可以透過 PS_ON relay 去讓主機重開」。
實機發現：主機重開後第一次斷電再上電 NVMe 認得回來，第二次就認不到（跟 ramp 時間無關）→
認不到碟時要重開測試主機，下一個 case 才是乾淨的狀態。

繼電器設定跟 All in Test tool 共用（%APPDATA%/U2TestSuite/shared.json）：
  usbrelay.backend／usbrelay.serial（裝置）、spor.relay_ch（通道，預設 1）、spor.relay_wiring（接法，預設 NC）。
流程：PS_ON# 放開（主機斷電）→ 停 off_s（5 s）→ PS_ON# 拉低（開機）
→ 等 w2agent／u2agent 重新連上（最多 boot_s）→ 再等 settle_s（Windows 列舉完 NVMe）。
DUT 的 VIN（N6705）不動：重開期間 DUT 照樣有電。
"""
from __future__ import annotations

import time

OFF_S = 5.0           # PS_ON# 放開多久就開機（12-04 使用者：「USB relay … 改為 5 秒開機」）
DROP_S = 5.0          # 不等 pclink 偵測斷線（實機要 1 分多鐘）：放開 OFF_S 就拉低開機；開機後再等「斷線 → 連上」
BOOT_S = 240.0        # 開機到 agent 重新連上最多多久
SETTLE_S = 5.0        # 連上之後再等一下（Windows 列舉裝置）
POLL_S = 1.0


def relay_settings(S):
    """All in Test 共用設定 → (backend, serial, channel, wiring)"""
    from u2core import usbrelay as UR

    def tv(tab, name, default):
        try:
            return str(S.tab_var(tab, name, default).get() or default)
        except Exception:  # noqa: BLE001
            return default
    try:
        ch = int(float(tv("spor", "relay_ch", "1")))
    except ValueError:
        ch = 1
    return (tv("usbrelay", "backend", UR.BACKENDS[0]), tv("usbrelay", "serial", "自動"), ch,
            UR.wiring_key(tv("spor", "relay_wiring", "nc")))


def open_relay(S):
    """連上 USB 繼電器 → Relay（失敗丟例外）"""
    from u2core import usbrelay as UR
    be, sn, ch, wr = relay_settings(S)
    r = UR.Relay(be, sn, ch, wr)
    r.connect()
    return r


def cycle(relay, state, log=print, stop_evt=None, off_s=OFF_S, drop_s=DROP_S, boot_s=BOOT_S, settle_s=SETTLE_S,
          poll_s=POLL_S, sleep=time.sleep, now=time.monotonic, during_off=None):
    """用繼電器重開測試主機一次。state() → "ok"／"lost"／"off"（u2core.pclink.linux_state）。
    during_off()：主機斷電期間要做的事（12-04：DUT VIN 也斷電再上電，SSD 才會真的 POR）；做完才拉低開機。
    → (成功, 說明)。任何情況下結束前都會把 PS_ON# 拉回開機。"""
    def stopped():
        return stop_evt is not None and stop_evt.is_set()

    t0 = now()
    try:
        log(f"⏻ 測試主機重開：PS_ON# 放開（{relay.desc() if hasattr(relay, 'desc') else 'USB 繼電器'}）")
        relay.host(False)
        if during_off is not None:
            try:
                msg = during_off()
                if msg:
                    log(msg)
            except Exception as e:  # noqa: BLE001
                log(f"⚠ 主機斷電期間 DUT 上下電失敗：{type(e).__name__}: {e}")
        while True:                                   # 停 off_s（看到斷線也至少停 off_s）
            dt = now() - t0
            if stopped():
                return False, "使用者停止"
            if dt >= off_s and (state() != "ok" or dt >= drop_s):
                break
            sleep(poll_s)
        gone = state() != "ok"
        relay.host(True)
        t_on = now()
        log(f"⏻ PS_ON# 拉低（開機），斷電 {t_on - t0:.0f} s → 等測試主機斷線再連回（最多 {boot_s:g} s）")
        # 12-04 實機：PS_ON 放開 40 s 內 pclink 還是 "ok"（斷線偵測要 1 分多鐘）→ 開機後一定要先看到「斷線」，
        # 再看到「連上」才算回來；不然會把舊連線當成已經開機完成。
        seen_lost = gone
        while now() - t_on < boot_s:
            if stopped():
                return False, "使用者停止"
            sleep(poll_s)
            st = state()
            if st != "ok":
                seen_lost = True
            elif seen_lost:
                sleep(settle_s)
                return True, f"測試主機重開完成：開機 {now() - t_on:.0f} s 後重新連上"
        if not seen_lost:
            return False, (f"PS_ON 放開／拉低後 {boot_s + (t_on - t0):.0f} s 測試主機連線一直沒斷 → "
                           "繼電器可能沒接到 PS_ON#，或接法（NC／NO）設反")
        return False, f"測試主機重開後 {boot_s:g} s 內沒連回來 → 需人工處理"
    except Exception as e:  # noqa: BLE001
        return False, f"測試主機重開失敗：{type(e).__name__}: {e}"
    finally:
        try:
            if getattr(relay, "host_state", True) is False:
                relay.host(True)
        except Exception:  # noqa: BLE001
            pass


def reboot(S, state, log=print, stop_evt=None, **kw):
    """連繼電器 → cycle → 關繼電器。→ (成功, 說明)"""
    try:
        r = open_relay(S)
    except Exception as e:  # noqa: BLE001
        return False, f"USB 繼電器開不起來：{e}"
    try:
        return cycle(r, state, log=log, stop_evt=stop_evt, **kw)
    finally:
        try:
            r.close()
        except Exception:  # noqa: BLE001
            pass

"""P308: giam sat watcher — chay moi 5 phut bang tac vu Windows (scripts\\giam_sat_watcher.bat).

Vi sao: 08/12 DB dung o #199961 tu 14:54 (thieu 7 ky luc 15:36) ma khong ai biet. Watchdog
trong watcher chi bat vong lap TREO; watcher chet han / cua so bi dong / may khoi dong lai thi
khong gi tu chay lai, va chinh watcher thi khong the bao Telegram khi no da chet.

Doc watcher_nhip.json (watcher ghi moi vong, xem sync_to_supabase.ghi_nhip):
  - nhip cu hon NHIP_CU_GIAY            -> watcher chet / treo     -> bat lai
  - trong gio quay ma khong co ky moi qua KHONG_KY_GIAY -> bat lai (phien moi), cho lau hon
  - co file watcher_tat.flag (scripts\\tat_he_thong.bat) -> nguoi dung tat co chu dich, KHONG dong vao
Bat lai = tat dung PID watcher (khong bao gio taskkill /IM python.exe), dam bao co cua so
start_watcher.bat (vong lap tu chay lai python sau 30 giay), roi gui Telegram.
Chi dung thu vien chuan — khong can cai gi them.
"""
import json, os, subprocess, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone

GOC = os.path.dirname(os.path.abspath(__file__))
NHIP_FILE = os.environ.get('WATCHER_NHIP_FILE') or os.path.join(GOC, 'watcher_nhip.json')
TRANG_THAI_FILE = os.path.join(GOC, 'giam_sat_trang_thai.json')
CO_TAT_FILE = os.path.join(GOC, 'watcher_tat.flag')

NHIP_CU_GIAY = 600           # watcher ghi nhip moi ~10 giay; 10 phut khong ghi = chet / treo
KHONG_KY_GIAY = 1800         # trong gio quay, 30 phut khong chen duoc ky nao -> bat lai
NGHI_SAU_BAT_LAI_GIAY = 600  # sau khi bat lai, cho watcher len roi moi xet tiep
NGHI_KHONG_KY_GIAY = 1800    # khong co ky: bat lai khong chua duoc Vietlott chet -> thua hon


def _gio_ky():
    sys.path.insert(0, GOC)
    import gio_ky
    return gio_ky


def quyet_dinh(nhip, bay_gio: float, co_tat: bool, bat_lai_cuoi: float, trong_gio_phut_khong_ky=None,
               so_lan: int = 0):
    """-> (hanh_dong, ly_do). hanh_dong: 'khong' | 'bat_lai'.
    trong_gio_phut_khong_ky: so phut trong gio quay chua co ky moi (None = khong biet / ngoai gio)."""
    if co_tat:
        return 'khong', 'nguoi dung tat co chu dich (watcher_tat.flag)'
    if nhip is None:
        ly_do, nghi = 'chua co file nhip (watcher chua tung chay hoac da bi xoa)', NGHI_SAU_BAT_LAI_GIAY
    else:
        tuoi = bay_gio - float(nhip.get('luc') or 0)
        if tuoi > NHIP_CU_GIAY:
            ly_do, nghi = f'nhip tim cu {int(tuoi // 60)} phut (watcher chet hoac treo)', NGHI_SAU_BAT_LAI_GIAY
        elif trong_gio_phut_khong_ky is not None and trong_gio_phut_khong_ky * 60 > KHONG_KY_GIAY:
            ly_do, nghi = f'{int(trong_gio_phut_khong_ky)} phut khong co ky moi trong gio quay', NGHI_KHONG_KY_GIAY
        else:
            return 'khong', 'binh thuong'
    if so_lan >= 3:
        nghi *= 6        # da bat lai 3 lan lien tiep ma van hong -> dung giay xao, nghi lau hon
    if bay_gio - bat_lai_cuoi < nghi:
        return 'khong', f'{ly_do} — nhung vua bat lai {int((bay_gio - bat_lai_cuoi) // 60)} phut truoc, cho them'
    return 'bat_lai', ly_do


def doc_json(path):
    try:
        with open(path, encoding='utf-8') as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except Exception:
        return None


def doc_env(path=None) -> dict:
    kq = {}
    try:
        with open(path or os.path.join(GOC, '.env'), encoding='utf-8-sig') as f:
            for dong in f:
                dong = dong.strip()
                if not dong or dong.startswith('#') or '=' not in dong:
                    continue
                k, v = dong.split('=', 1)
                kq[k.strip()] = v.strip().strip('"').strip("'")
    except Exception:
        pass
    return kq


def gui_telegram(text: str, env: dict = None) -> bool:
    env = env if env is not None else doc_env()
    tok = os.environ.get('TELEGRAM_BOT_TOKEN') or env.get('TELEGRAM_BOT_TOKEN')
    chat = os.environ.get('TELEGRAM_CHAT_ID') or env.get('TELEGRAM_CHAT_ID')
    if not tok or not chat:
        return False
    try:
        data = urllib.parse.urlencode({'chat_id': chat, 'text': text, 'parse_mode': 'HTML'}).encode()
        with urllib.request.urlopen(f'https://api.telegram.org/bot{tok}/sendMessage', data, timeout=10) as r:
            return r.status == 200
    except Exception as e:
        print('telegram loi:', type(e).__name__)
        return False


def _chay(lenh: list) -> str:
    try:
        return subprocess.run(lenh, capture_output=True, text=True, timeout=30).stdout or ''
    except Exception:
        return ''


def _ghi_trang_thai(v: dict) -> None:
    try:
        with open(TRANG_THAI_FILE, 'w', encoding='utf-8') as f:
            json.dump(v, f)
    except Exception as e:
        print('khong ghi duoc trang thai:', e)


def vong_lap_con_song() -> bool:
    """Co cua so cmd chay start_watcher.bat khong (no tu chay lai python sau 30 giay)."""
    if os.name != 'nt':
        return False
    out = _chay(['powershell', '-NoProfile', '-Command',
                 "@(Get-CimInstance Win32_Process | Where-Object { $_.Name -eq 'cmd.exe' -and "
                 "$_.CommandLine -like '*start_watcher.bat*' }).Count"])
    return out.strip().isdigit() and int(out.strip()) > 0


def tat_watcher(nhip) -> None:
    """Tat DUNG tien trinh watcher theo PID — khong bao gio taskkill /IM python.exe."""
    pid = (nhip or {}).get('pid')
    if not pid:
        return
    if os.name == 'nt':
        _chay(['taskkill', '/F', '/PID', str(int(pid))])
    else:
        try:
            os.kill(int(pid), 9)
        except Exception:
            pass


def bat_watcher() -> None:
    bat = os.path.join(GOC, 'scripts', 'start_watcher.bat')
    if os.name == 'nt':
        subprocess.Popen(f'start "Bingo18 Watcher" /min "{bat}"', shell=True, cwd=GOC)


def chay(bay_gio: float = None, tat=tat_watcher, bat=bat_watcher, con_song=vong_lap_con_song,
         tg=gui_telegram, doc=doc_json) -> str:
    bay_gio = time.time() if bay_gio is None else bay_gio
    nhip = doc(NHIP_FILE)
    tt = doc(TRANG_THAI_FILE) or {}
    phut = None
    if nhip and nhip.get('ky_moi_luc'):
        g = _gio_ky()
        phut = g.phut_khong_co_ky(datetime.fromtimestamp(bay_gio, timezone.utc).replace(tzinfo=None),
                                  datetime.fromtimestamp(float(nhip['ky_moi_luc']), timezone.utc).replace(tzinfo=None))
    hanh_dong, ly_do = quyet_dinh(nhip, bay_gio, os.path.exists(CO_TAT_FILE),
                                  float(tt.get('bat_lai_luc') or 0), phut, int(tt.get('so_lan') or 0))
    print(f"[{datetime.fromtimestamp(bay_gio):%d/%m %H:%M:%S}] {hanh_dong}: {ly_do}")
    if hanh_dong != 'bat_lai':
        if ly_do == 'binh thuong' and tt.get('so_lan'):
            _ghi_trang_thai({'bat_lai_luc': tt.get('bat_lai_luc'), 'so_lan': 0})     # hoi phuc
        return hanh_dong
    song = con_song()
    tat(nhip)
    if not song:
        bat()
    _ghi_trang_thai({'bat_lai_luc': bay_gio, 'ly_do': ly_do, 'so_lan': int(tt.get('so_lan') or 0) + 1})
    tg("🔧 <b>GIÁM SÁT: đã bật lại watcher</b>\n"
       f"Lý do: {ly_do}.\n"
       + ("Cửa sổ vòng lặp còn sống, watcher tự chạy lại sau ~30 giây." if song
          else "Cửa sổ vòng lặp (start_watcher.bat) không còn — đã mở lại.")
       + "\nWatcher sẽ tự bù các kỳ thiếu khi chạy lại.")
    return hanh_dong


if __name__ == '__main__':
    chay()

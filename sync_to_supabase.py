"""
sync_to_supabase.py  —  v4.1
====================================
Bảng: public.draw_history
  - draw_number  (INTEGER PRIMARY KEY)
  - draw_time    (TIMESTAMP)
  - numbers      (TEXT, dạng '[3, 4, 4]')
  - size_category (TEXT: 'LON'/'HOA'/'NHO')
  - sum_value    (INTEGER)
  - created_at   (TIMESTAMP)

Cách dùng:
  python sync_to_supabase.py --mode test    # kiểm tra kết nối
  python sync_to_supabase.py --mode bulk    # sync các kỳ MỚI hơn kỳ cuối trong DB
  python sync_to_supabase.py --mode gaps    # bù các kỳ THIẾU Ở GIỮA
  python sync_to_supabase.py --mode watch   # chạy liên tục mỗi 60s
"""
import argparse, json, logging, os, sys, time, re, threading, subprocess
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from dotenv import load_dotenv
load_dotenv()

import requests
from bs4 import BeautifulSoup
import psycopg2
from vietlott_fetcher import fetch_from_github
import lap_lai
import sau_bo
import gio_ky

class _CheBiMat(logging.Filter):
    """P297: 20/11 dong 'Telegram html: ... /bot<TOKEN>/sendMessage' ghi nguyen token
    bot vao sync.log (requests dua URL vao loi). Che token o MOI dong log."""
    _MAU = re.compile(r'bot\d{5,}:[A-Za-z0-9_-]{20,}')

    def filter(self, record):
        try:
            msg = record.getMessage()
            sach = self._MAU.sub('bot***', msg)
            if sach != msg:
                record.msg, record.args = sach, ()
        except Exception:
            pass
        return True


logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler('sync.log', encoding='utf-8'),
    ]
)
for _h in logging.getLogger().handlers:
    _h.addFilter(_CheBiMat())
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────
DB_CONFIG = {
    'host':            os.environ.get('DB_HOST', ''),
    'port':            int(os.environ.get('DB_PORT') or 5432),
    'dbname':          os.environ.get('DB_NAME', 'postgres'),
    'user':            os.environ.get('DB_USER', ''),
    'password':        os.environ.get('DB_PASSWORD', ''),
    'sslmode':         'require',
    'connect_timeout': 15,
    # P279: watcher giu MOT ket noi dung mai. Supabase rot ket noi im lang (28/10
    # 12:49) thi lenh dang chay cho tra loi MAI MAI — Windows mac dinh 2 tieng moi
    # do ra ket noi chet — watcher dung im khong bao loi. Keepalive: ~1 phut.
    'keepalives':          1,
    'keepalives_idle':     30,
    'keepalives_interval': 10,
    'keepalives_count':    3,
}

# P279: canh gac — vong lap watch khong xong mot vong trong ngan nay giay = treo
# (DB, mang, Telegram... bat cu cho nao). Chi tu thoat khi chay qua
# scripts/start_watcher.bat (dat BINGO_WATCHDOG=1) vi bat se khoi dong lai;
# chay tay thi chi ghi loi, khong tu tat.
WATCHDOG_GIAY = 1200
_NHIP = [time.time()]
# P308: vong lap van chay nhung KHONG co ky moi qua lau trong gio quay (Vietlott tra trang cu,
# phien HTTP hong...) -> chi watchdog "dung vong" khong bat duoc. Nay thoat sau ngan nay giay
# de start_watcher.bat chay lai (phien moi, trang thai moi). Dem tu luc tien trinh khoi dong,
# nen toi da 1 lan/30 phut — khong quay vong khi Vietlott chet that.
KHONG_KY_THOAT_GIAY = 1800
_NHIP_KY = [time.time()]        # luc cuoi cung chen duoc ky moi (hoac luc khoi dong)

# P308: file nhip tim cho scripts\giam_sat_watcher (tac vu Windows 5 phut/lan): watcher chet
# han / treo khong tu chay lai duoc thi giam sat bat lai va bao Telegram.
NHIP_FILE = os.environ.get('WATCHER_NHIP_FILE') or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), 'watcher_nhip.json')


def ghi_nhip(ky_cuoi=None, ky_moi_luc=None, file: str = None) -> None:
    """Ghi {pid, luc, ky_cuoi, ky_moi_luc} (epoch giay) — nguyen tu, loi thi bo qua."""
    f = file or NHIP_FILE
    try:
        tmp = f + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump({'pid': os.getpid(), 'luc': time.time(), 'ky_cuoi': ky_cuoi,
                       'ky_moi_luc': ky_moi_luc if ky_moi_luc is not None else _NHIP_KY[0]}, fh)
        os.replace(tmp, f)
    except Exception as e:
        logger.debug("ghi nhip: %s", e)


def doc_nhip(file: str = None):
    try:
        with open(file or NHIP_FILE, encoding='utf-8') as fh:
            v = json.load(fh)
        return v if isinstance(v, dict) else None
    except Exception:
        return None


def _canh_gac():
    while True:
        time.sleep(30)
        tre = time.time() - _NHIP[0]
        if tre <= WATCHDOG_GIAY:
            # P308: vong van chay nhung khong co ky moi qua lau trong gio quay
            # (phut_khong_co_ky: chi tinh trong gio quay va khong som hon 06:06 hom nay)
            ky_tre = gio_ky.phut_khong_co_ky(datetime.now(timezone.utc).replace(tzinfo=None),
                                             datetime.fromtimestamp(_NHIP_KY[0], timezone.utc).replace(tzinfo=None)) * 60
            if ky_tre > KHONG_KY_THOAT_GIAY and os.environ.get('BINGO_WATCHDOG') == '1':
                logger.error("WATCHDOG: %d phut khong co ky moi trong gio quay — thoat de start_watcher.bat "
                             "chay lai (phien moi)", ky_tre // 60)
                logging.shutdown()
                os._exit(75)
            continue
        if os.environ.get('BINGO_WATCHDOG') == '1':
            logger.error("WATCHDOG: vong lap watch dung %d phut — thoat de start_watcher.bat chay lai", tre // 60)
            logging.shutdown()
            os._exit(75)
        logger.error("WATCHDOG: vong lap watch dung %d phut — dong cua so nay va chay lai "
                     "(nen chay bang scripts\\start_watcher.bat de tu khoi dong lai)", tre // 60)
        _NHIP[0] = time.time()      # khong bao lai moi 30s


TABLE          = '"public"."draw_history"'
FETCH_INTERVAL = 10   # giây

CLOUD_RUN_URL  = os.environ.get('CLOUD_RUN_URL', '')
TRIGGER_SECRET = os.environ.get('TRIGGER_SECRET', '').strip()

TELEGRAM_TOKEN = os.environ.get('TELEGRAM_BOT_TOKEN', '')
TELEGRAM_CHAT  = os.environ.get('TELEGRAM_CHAT_ID', '')
# #18: chỉ announce khi conf >= ngưỡng (0.0 = luôn announce)

_tg_last_sent: float = 0.0
_MIN_TG_INTERVAL = 2.5  # seconds minimum between any two Telegram sends

BASE_URL    = "https://vietlott.vn"
HOME_URL    = f"{BASE_URL}/"
DETAIL_URL  = f"{BASE_URL}/vi/trung-thuong/ket-qua-trung-thuong/view-detail-bingo18-result"
HEADERS     = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept-Language': 'vi,en-US;q=0.7,en;q=0.3',
}
# ──────────────────────────────────────────────────────────────


# ══════════════════════════════════════════════════════════════
#  VIETLOTT FETCHER
# ══════════════════════════════════════════════════════════════

# P306: 03/12 vietlott.vn mo duoc bang 4G (toi #199163) nhung IP nha bi chan/timeout,
# DB ket o #199134. VIETLOTT_PROXY (vd http://user:pass@host:port) chi ap cho request toi
# Vietlott — Supabase/Telegram/app trong may van di mang nha. De trong = nhu cu.
VIETLOTT_PROXY = os.environ.get('VIETLOTT_PROXY', '').strip()


def _tao_phien_vl() -> requests.Session:
    s = requests.Session()
    s.headers.update(HEADERS)
    if VIETLOTT_PROXY:
        s.proxies.update({'http': VIETLOTT_PROXY, 'https': VIETLOTT_PROXY})
    return s


_session = _tao_phien_vl()


def _parse_bingo18(html: str) -> list:
    """Parse HTML → list of draw dicts."""
    soup    = BeautifulSoup(html, 'lxml')
    results = []

    for div in soup.find_all('div', class_='CssDivBingo'):
        balls = div.find_all('span', class_='bong_tron_bingo')
        nums  = []
        for b in balls:
            try:
                n = int(b.get_text(strip=True))
                if 1 <= n <= 18:
                    nums.append(n)
            except ValueError:
                pass
        if not nums:
            continue

        tr = div.find_parent('tr')
        if not tr:
            continue

        draw_id   = None
        draw_date = None

        for link in tr.find_all('a', href=True):
            m = re.search(r'[?&]id=(\d+)', link['href'])
            if m:
                draw_id = int(m.group(1))
                break

        if not draw_id:
            m = re.search(r'#0*(\d+)', tr.get_text())
            if m:
                draw_id = int(m.group(1))

        tds = tr.find_all('td')
        if tds:
            m2 = re.search(r'(\d{2}/\d{2}/\d{4})', tds[0].get_text())
            if m2:
                d, mo, y = m2.group(1).split('/')
                draw_date = f"{y}-{mo}-{d}"  # date only; time assigned by caller

        total = None
        size  = None
        if len(tds) >= 4:
            try:
                total = int(tds[2].get_text(strip=True))
            except:
                pass
            size = tds[3].get_text(strip=True)

        if nums:
            results.append({
                'draw_id':   draw_id,
                'numbers':   nums,
                'draw_date': draw_date or datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                'total':     total,
                'size':      size,
            })

    return results


_VL_BAO = {'loai': None, 'luc': 0.0}


def _bao_vietlott(loai: str, msg: str):
    """P280: Vietlott tra loi la thi GHI RA — truoc day non-200 bi bo qua im lang,
    watcher cu bao "Khong co ky moi" trong khi Vietlott da co 7 ky moi (28/10 13:3x).
    Chi in khi loai loi doi hoac moi 60s, khoi tran man hinh moi 10s."""
    now = time.time()
    if loai != _VL_BAO['loai'] or now - _VL_BAO['luc'] >= 60:
        logger.warning("Vietlott: %s", msg)
        _VL_BAO.update(loai=loai, luc=now)


# P305: 03/12 vietlott.vn timeout (15s) lien tuc, watcher ket o #199134 hang gio, van
# hoi lai moi 10s: moi vong ton ~45s cho timeout (homepage + 2 trang ky), phien HTTP cu
# khong bao gio duoc lam moi, log van ghi "Khong co ky moi" nhu the Vietlott dang binh thuong.
# Nay: (1) timeout ngan, tach connect/read; (2) dem loi MANG lien tiep -> lui dan nhip hoi
# (10s -> toi da 120s), (3) tu lam moi phien HTTP sau vai loi, (4) loi mang tren trang ky
# tra LIMIT (thu lai sau) thay vi None — truoc day timeout bi ghi vao danh sach
# "Vietlott khong co" vinh vien (cung loi nhu P271 voi 429).
VL_TIMEOUT = (6, 12)          # (ket noi, doc) giay
LOI_MANG_LAM_MOI = 3          # tu lam moi phien HTTP sau ngan nay loi mang lien tiep
CHO_TOI_DA = 120              # tran nhip hoi khi Vietlott chet, giay
_VL_LOI = {'lien_tiep': 0, 'tu': 0.0}


def _vl_loi_mang(e) -> None:
    """Ghi 1 loi mang (timeout / mat ket noi). Du so lan thi lam moi phien HTTP."""
    global _session
    if _VL_LOI['lien_tiep'] == 0:
        _VL_LOI['tu'] = time.time()
    _VL_LOI['lien_tiep'] += 1
    n = _VL_LOI['lien_tiep']
    if n % LOI_MANG_LAM_MOI == 0:
        try:
            _session.close()
        except Exception:
            pass
        _session = _tao_phien_vl()
        logger.warning("Vietlott: %d loi mang lien tiep (%s) — da lam moi phien HTTP", n, e)


def _vl_ok() -> None:
    """Vietlott tra loi (ke ca HTTP loi) = mang thong; xoa bo dem."""
    if _VL_LOI['lien_tiep'] >= LOI_MANG_LAM_MOI:
        logger.info("Vietlott: tro lai binh thuong sau %d loi mang (%d giay)",
                    _VL_LOI['lien_tiep'], int(time.time() - _VL_LOI['tu']))
    _VL_LOI['lien_tiep'] = 0


def cho_sau_loi(n: int, co: int = None) -> float:
    """Giay ngu truoc vong sau khi da co n loi mang lien tiep: 10s cho 2 loi dau, roi
    gap doi moi loi (20, 40, 80), tran CHO_TOI_DA. Phai nho hon WATCHDOG_GIAY nhieu."""
    co = FETCH_INTERVAL if co is None else co
    if n < LOI_MANG_LAM_MOI:
        return co
    return min(co * 2 ** (n - LOI_MANG_LAM_MOI + 1), CHO_TOI_DA)


def fetch_homepage() -> list:
    try:
        r = _session.get(HOME_URL, timeout=VL_TIMEOUT)
        _vl_ok()
        if r.status_code == 200:
            kq = _parse_bingo18(r.text)
            if not kq:
                _bao_vietlott('home-rong', f"trang chu HTTP 200 nhung khong doc duoc ky nao "
                                           f"({len(r.text)} ky tu) — trang doi giao dien / trang chan bot?")
            return kq
        _bao_vietlott(f'home-{r.status_code}', f"trang chu tra HTTP {r.status_code}"
                      + (" (bi gioi han toc do)" if r.status_code == 429 else ""))
    except requests.exceptions.RequestException as e:
        _vl_loi_mang(e)
        _bao_vietlott('home-loi', f"trang chu loi ket noi (lan {_VL_LOI['lien_tiep']} lien tiep): {e}")
    except Exception as e:
        _bao_vietlott('home-loi', f"trang chu loi ket noi: {e}")
    return []


# P306: NGUON PHU khi vietlott.vn khong tra duoc gi (chan IP / timeout / 403 / 429).
# xosominhngoc.net.vn/bingo18 liet ke cac ky da quay (khoi <article class="vkt-bingo18">:
# "Mo thuong ... ngay dd/mm/yyyy", "Ky ve #id", 3 <li> so, "Tong 3 so: N"). Ky DANG QUAY
# (so nhay ngau nhien, khong co dong "Tong 3 so") bi bo. Chi dung khi Vietlott khong co gi;
# trang nay co luc tre hon Vietlott nhieu ky (03/12 14:28 van o #199134 trong khi Vietlott
# da toi #199163) nen KHONG phai giai phap chinh — cach chinh la VIETLOTT_PROXY / mang khac.
NGUON_PHU_URL = os.environ.get('NGUON_PHU_URL', 'https://xosominhngoc.net.vn/bingo18').strip()
NGUON_PHU_NGHI = 60          # giay toi thieu giua 2 lan hoi nguon phu
_NGUON_PHU = {'luc': 0.0}


def parse_nguon_phu(html: str) -> list:
    """HTML Minh Ngoc -> [{'draw_id','numbers','draw_date','total','size'}], bo ky dang quay
    va ky khong khop (so ngoai 1-6, tong ghi tren trang khac tong 3 so)."""
    soup = BeautifulSoup(html, 'lxml')
    kq = []
    for art in soup.select('article.vkt-bingo18'):
        kv = art.select_one('a.vk-kyve b')
        bong = art.select('ul.vk-bong li')
        jp = art.select_one('p.vk-jp')
        if not kv or len(bong) != 3 or not jp:
            continue                                   # ky dang quay
        m = re.search(r'#(\d+)', kv.get_text())
        try:
            nums = [int(b.get_text(strip=True)) for b in bong]
        except ValueError:
            continue
        mt = re.search(r'T\S*ng 3 s\S*:\s*(\d+)', jp.get_text())
        if not m or not all(1 <= n <= 6 for n in nums):
            continue
        if mt and int(mt.group(1)) != sum(nums):
            logger.warning("Nguon phu: #%s tong ghi %s khac tong 3 so %d — bo qua", m.group(1), mt.group(1), sum(nums))
            continue
        ngay = None
        md = re.search(r'(\d{2})/(\d{2})/(\d{4})', art.get_text(' '))
        if md:
            ngay = f"{md.group(3)}-{md.group(2)}-{md.group(1)}"
        kq.append({'draw_id': int(m.group(1)), 'numbers': nums,
                   'draw_date': ngay or datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
                   'total': sum(nums), 'size': None})
    return kq


def fetch_nguon_phu() -> list:
    """Ky da quay tu nguon phu; [] neu loi. Khong qua VIETLOTT_PROXY."""
    try:
        r = requests.get(NGUON_PHU_URL, headers=HEADERS, timeout=VL_TIMEOUT)
        if r.status_code != 200:
            logger.warning("Nguon phu HTTP %d", r.status_code)
            return []
        return parse_nguon_phu(r.text)
    except Exception as e:
        logger.warning("Nguon phu loi: %s", e)
        return []


LIMIT = 'LIMIT'   # P271: Vietlott trả 429 — KHÔNG phải "kỳ không tồn tại", phải thử lại sau


def fetch_detail(draw_id: int, tries: int = 3):
    """Dict kết quả | None (kỳ không có / lỗi khác) | LIMIT (bị giới hạn tốc độ).

    P271: trước đây 429 bị coi là None, và va_lo_hong_tu_vietlott ghi kỳ đó vào
    danh sách "Vietlott không có" — vĩnh viễn đến khi khởi động lại. Đó là lý do
    55 kỳ thiếu không tự bù được.
    """
    url = f"{DETAIL_URL}?nocatche=1&id={draw_id:07d}"
    for lan in range(tries):
        try:
            r = _session.get(url, timeout=VL_TIMEOUT)
            _vl_ok()
            if r.status_code == 429:
                logger.warning("Vietlott 429 khi hỏi #%d (lần %d/%d)", draw_id, lan + 1, tries)
                if lan + 1 < tries:          # P290: lần cuối thì khỏi ngủ — chỉ làm treo vòng gọi
                    time.sleep(20 * (lan + 1))
                continue
            if r.status_code == 200:
                results = _parse_bingo18(r.text)
                if results:
                    result = results[0]
                    if not result.get('draw_id'):
                        result['draw_id'] = draw_id
                    return result
            else:
                _bao_vietlott(f'detail-{r.status_code}', f"trang ky #{draw_id} tra HTTP {r.status_code}")
            return None
        except requests.exceptions.RequestException as e:
            # P305: timeout/mat ket noi KHONG phai "ky khong ton tai" -> LIMIT (thu lai sau)
            _vl_loi_mang(e)
            _bao_vietlott('detail-loi', f"trang ky #{draw_id} loi ket noi: {e}")
            return LIMIT
        except Exception as e:
            _bao_vietlott('detail-loi', f"trang ky #{draw_id} loi: {e}")
            return None
    return LIMIT


def get_latest() -> dict | None:
    results = fetch_homepage()
    if not results:
        return None
    return max(results, key=lambda x: x['draw_id'])


# P308: KHONG NHAY QUA KY LO. Truoc day vong do tung ky coi "chua co" roi di tiep, ky sau
# co thi lay luon -> ky bi lo (08/12 #199957) khong bao gio duoc hoi lai o vong live (DB
# da len #199958) va khong co tin ky. Nay chi nhan cac ky LIEN TIEP tu last_id+1; thieu ky
# nao thi hoi dung ky do, chua co thi DUNG (vong sau hoi lai). Cho toi da GAP_CHO_GIAY roi
# moi bo qua ky do — de mot ky Vietlott that su khong co (vd #180152) khong chan watcher mai
# mai; ky bo qua se duoc bu sau boi va_lo_hong_tu_vietlott / fill_gaps.
GAP_CHO_GIAY = 180
VA_LO_HONG_GIAY = 120           # watcher kiem tra lo hong trong DB moi 2 phut (chi 1 SELECT neu khong thieu)
HOI_TOI_DA_MOI_VONG = 8        # so lan hoi trang ky rieng le moi vong (moi lan toi da ~18s)
_KY_LO = {}                    # draw_id -> thoi diem dau tien thay thieu


def chon_ky_lien_tiep(last_id: int, co: dict, lay_ky, now: float = None,
                      cho: dict = None, toi_da: int = 30, hoi_toi_da: int = HOI_TOI_DA_MOI_VONG) -> list:
    """Cac ky LIEN TIEP last_id+1, last_id+2, ... theo thu tu.
    co: {draw_id: draw} da doc duoc (trang chu / nguon phu).
    lay_ky(id) -> draw | None (khong co) | LIMIT (loi mang/429); chi goi cho ky khong co trong `co`.
    Dung o ky dau tien khong lay duoc; ky do bi bo qua chi khi da cho >= GAP_CHO_GIAY va
    ky ngay sau no co that."""
    cho = _KY_LO if cho is None else cho
    now = time.time() if now is None else now
    out = []
    hoi = 0
    i = last_id + 1
    while len(out) < toi_da:
        d = co.get(i)
        if d is None:
            if hoi >= hoi_toi_da:
                break
            hoi += 1
            d = lay_ky(i)
            if d == LIMIT:
                logger.warning("Poll #%d: Vietlott giới hạn tốc độ (429) hoặc lỗi mạng — để vòng sau", i)
                break
        if d:
            cho.pop(i, None)
            out.append(d)
            logger.info("Poll ✅ #%d: %s", i, d['numbers'])
            i += 1
            continue
        # ky i chua co
        dau = cho.setdefault(i, now)
        if now - dau < GAP_CHO_GIAY:
            logger.debug("Poll ⏳ #%d: chưa có (chờ %ds)", i, int(now - dau))
            break
        ke = co.get(i + 1)
        if ke is None and hoi < hoi_toi_da:
            hoi += 1
            ke = lay_ky(i + 1)
        if ke and ke != LIMIT:
            logger.warning("Bỏ qua kỳ #%d: nguồn không có sau %ds trong khi #%d đã có — sẽ bù sau",
                           i, int(now - dau), i + 1)
            cho.pop(i, None)
            co[i + 1] = ke
            i += 1
            continue
        break
    for k in [k for k in cho if k <= last_id]:
        cho.pop(k, None)
    return out


# P308: ky Vietlott chua dang nhung nguon phu da dang — nho de DOI CHIEU khi Vietlott
# song lai (nguon phu co luc tre/sai). {draw_id: [3 so]}
_TU_NGUON_PHU = {}
_HOME_GAN_NHAT = {'luc': 0.0, 'ky': {}}


def get_new_since(last_id: int, bay_gio_utc=None) -> list:
    """
    Lấy các kỳ mới liền sau last_id (P308: chỉ nhận kỳ LIÊN TIẾP, không nhảy qua kỳ lỡ).
    Bước 1: trang chủ Vietlott. Bước 2: hỏi từng trang kỳ cho kỳ còn thiếu.
    Bước 3 (P306/P308): Vietlott không trả gì, HOẶC trả trang cũ (theo lịch quay lẽ ra đã
    có kỳ mới quá TRE_NGUON_CU_PHUT phút) -> hỏi nguồn phụ.
    """
    results = fetch_homepage()
    if results:
        _HOME_GAN_NHAT.update(luc=time.time(), ky={r['draw_id']: sorted(r.get('numbers') or []) for r in results if r.get('draw_id')})
    co = {r['draw_id']: r for r in results if r.get('draw_id')}
    # P305: Vietlott dang loi mang -> chi hoi toi da 1 trang ky/vong (khoi cho them timeout)
    n_loi = _VL_LOI['lien_tiep']
    new = chon_ky_lien_tiep(last_id, co, fetch_detail, hoi_toi_da=1 if n_loi else HOI_TOI_DA_MOI_VONG)
    if new:
        return new

    now_utc = bay_gio_utc or datetime.now(timezone.utc).replace(tzinfo=None)
    het_tin = not results
    # Vietlott song nhung cu: theo lich le ra da co ky moi tu lau (kể cả khi DB chi thieu 1 ky)
    cu = (not het_tin) and gio_ky.so_ky_tre(now_utc, last_id) >= 1
    if (het_tin or cu) and time.time() - _NGUON_PHU['luc'] >= NGUON_PHU_NGHI:
        _NGUON_PHU['luc'] = time.time()
        phu_co = {r['draw_id']: r for r in fetch_nguon_phu()}
        phu = chon_ky_lien_tiep(last_id, phu_co, lambda i: None)
        if phu:
            logger.warning("%s -> NGUON PHU: %d ky moi #%d-#%d",
                           "Vietlott khong tra loi" if het_tin else
                           "Vietlott tra trang cu (theo lich da co ky moi tu >%d phut)" % gio_ky.TRE_NGUON_CU_PHUT,
                           len(phu), phu[0]['draw_id'], phu[-1]['draw_id'])
            for r in phu:
                r['nguon_du_lieu'] = 'phu'      # P307: tin Telegram ghi rõ lấy từ nguồn phụ
                _TU_NGUON_PHU[r['draw_id']] = sorted(r['numbers'])
            return phu
    return []


def doi_chieu_nguon_phu(conn) -> list:
    """P308: Vietlott song lai -> doi chieu cac ky lay tu nguon phu voi trang chu Vietlott.
    Khac so thi SUA trong DB va tra [(draw_id, so_cu, so_moi)] de bao Telegram."""
    if not _TU_NGUON_PHU or not _HOME_GAN_NHAT['ky'] or time.time() - _HOME_GAN_NHAT['luc'] > 120:
        return []
    sai = []
    for dn in sorted(list(_TU_NGUON_PHU)):
        vl = _HOME_GAN_NHAT['ky'].get(dn)
        if vl is None:
            continue
        cu = _TU_NGUON_PHU.pop(dn)
        if vl != cu:
            sai.append((dn, cu, vl))
    # ky cu qua khong con tren trang chu thi bo, khoi phinh bo nho
    if len(_TU_NGUON_PHU) > 200:
        for dn in sorted(_TU_NGUON_PHU)[:-100]:
            _TU_NGUON_PHU.pop(dn, None)
    if not sai:
        return []
    ok = []
    try:
        cur = conn.cursor()
        for dn, cu, vl in sai:
            tong = sum(vl)
            cat = 'NHO' if tong <= 9 else ('HOA' if tong <= 11 else 'LON')
            cur.execute(f"UPDATE {TABLE} SET numbers = %s, size_category = %s, sum_value = %s "
                        f"WHERE draw_number = %s;", (str(vl), cat, tong, dn))
            ok.append((dn, cu, vl))
        conn.commit()
    except Exception as e:
        logger.error("doi chieu nguon phu: sua DB loi: %s", e)
        try:
            conn.rollback()
        except Exception:
            pass
    if ok:
        _tg_html("⚠️ <b>NGUỒN PHỤ ĐÃ LẤY SAI KỲ — đã sửa theo Vietlott</b>\n"
                 + '\n'.join(f"#{dn}: {''.join(map(str, cu))} → {''.join(map(str, vl))}" for dn, cu, vl in ok))
    return ok


# ══════════════════════════════════════════════════════════════
#  SUPABASE
# ══════════════════════════════════════════════════════════════

def get_conn():
    conn = psycopg2.connect(**DB_CONFIG)
    # P280: watcher giu MOT ket noi dung mai. Khong autocommit thi moi cau SELECT
    # mo mot transaction va GIU khoa doc toi lan commit sau ("idle in transaction").
    # Cloud Run khoi dong instance moi chay ALTER TABLE predictions -> cho khoa do
    # -> MOI truy van khac vao bang xep hang sau no -> ca app dung; 28/10 13:40
    # Postgres bao "deadlock detected" khi watcher chen #193427. Autocommit: moi
    # cau xong la nha khoa. Watcher khong co thao tac nao can gom nhieu cau.
    conn.autocommit = True
    return conn


_VN_TZ         = ZoneInfo("Asia/Ho_Chi_Minh")
_DRAW_INTERVAL = 6      # phút giữa 2 kỳ
_WINDOW_OPEN   = 6      # giờ VN game bắt đầu
_WINDOW_CLOSE  = 22     # giờ VN game đóng


def backdate_batch(newest: datetime, count: int) -> list:
    """P175: sinh `count` mốc thời gian UTC cho một lô kỳ, cũ nhất trước.

    Kỳ mới nhất trong lô vừa xổ nên lấy thời điểm hiện tại; các kỳ cũ hơn
    lùi dần 6 phút. Khi lùi qua 06:00 giờ VN thì nhảy về 21:54 hôm trước,
    vì game nghỉ từ 22:00 tới 06:00.

    Trước đây watcher đóng dấu CẢ LÔ bằng một mốc `now` duy nhất, nên mỗi
    lần watcher chết rồi sống lại là hàng chục kỳ bị dồn vào cùng một phút.
    """
    out = [newest]
    t = newest
    for _ in range(count - 1):
        t = t - timedelta(minutes=_DRAW_INTERVAL)
        v = t.astimezone(_VN_TZ)
        if v.hour < _WINDOW_OPEN:
            v = (v - timedelta(days=1)).replace(
                hour=_WINDOW_CLOSE - 1, minute=60 - _DRAW_INTERVAL,
                second=0, microsecond=0)
            t = v.astimezone(timezone.utc)
        out.append(t)
    out.reverse()
    return out


def get_last_draw_id(conn) -> int:
    cur = conn.cursor()
    cur.execute(f"SELECT MAX(draw_number) FROM {TABLE};")
    row = cur.fetchone()
    return row[0] if row and row[0] else 0


def size_to_category(size_text: str) -> str:
    """Unused — prefer computing from sum. Kept for reference only."""
    if not size_text:
        raise ValueError("size_to_category: empty text — compute from sum instead")
    s = size_text.strip().lower()
    if 'l' in s and 'n' not in s[:2]:
        return 'LON'
    if 'nh' in s or 'nho' in s:
        return 'NHO'
    if 'ho' in s:
        return 'HOA'
    raise ValueError(f"size_to_category: unrecognised text '{size_text}' — compute from sum instead")


def tinh_tong(draw: dict) -> int:
    """Tổng THẬT SỰ được ghi vào DB.

    Vietlott hay trả total=None (kỳ cũ lấy qua fetch_detail chẳng hạn), lúc đó
    phải tự cộng. Tách ra thành hàm riêng để dòng log in đúng con số đã ghi —
    trước đây log in thẳng draw.get('total') nên hiện "tổng=None" trong khi DB
    nhận giá trị đã cộng, nhìn cứ như dữ liệu hỏng.
    """
    return draw.get('total') or sum(draw['numbers'])


def gio_noi_suy(conn, dn: int):
    """P281: ky BU (lo hong) lay gio tu hai ky ke ben trong DB (xem gio_ky.py).
    Tra chuoi UTC hoac None."""
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT draw_number, draw_time FROM {TABLE} WHERE draw_number < %s "
                    f"ORDER BY draw_number DESC LIMIT 1", (dn,))
        truoc = cur.fetchone()
        cur.execute(f"SELECT draw_number, draw_time FROM {TABLE} WHERE draw_number > %s "
                    f"ORDER BY draw_number ASC LIMIT 1", (dn,))
        sau = cur.fetchone()
        t = gio_ky.gio_cho_ky_bu(dn, truoc, sau)    # P284: theo lich quay
        return t.strftime('%Y-%m-%d %H:%M:%S') if t else None
    except Exception as e:
        logger.debug("gio_noi_suy #%s: %s", dn, e)
        return None


def sua_gio_le(conn, lookback: int = 500) -> int:
    """P284: ky lech LICH QUAY > 4 phut -> dua ve dung lich (gio_ky.sua_theo_lich).
    Chay moi vong fill_gaps nen tu lanh ky bi ghi 07:00 / ghi muon."""
    try:
        sua = gio_ky.sua_gio_le(conn.cursor(), table=TABLE, lookback=lookback)
        for dn, cu, moi in sua:
            logger.info("sua gio #%d: %s -> %s (UTC)", dn, cu, moi.strftime('%H:%M'))
        return len(sua)
    except Exception as e:
        logger.warning("sua_gio_le: %s", e)
        return 0


def insert_draw(conn, draw: dict) -> bool:
    try:
        cur      = conn.cursor()
        nums_str = str(draw['numbers'])
        total    = tinh_tong(draw)
        cat      = 'NHO' if total <= 9 else ('HOA' if total <= 11 else 'LON')

        cur.execute(f"""
            INSERT INTO {TABLE}
                (draw_number, draw_time, numbers, size_category, sum_value, created_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
            ON CONFLICT (draw_number) DO NOTHING;
        """, (
            draw['draw_id'],
            draw.get('draw_date') or datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S'),
            nums_str,
            cat,
            total,
        ))
        conn.commit()
        return cur.rowcount > 0
    except Exception as e:
        conn.rollback()
        logger.error(f"Insert #{draw.get('draw_id')}: {e}")
        return False


# ══════════════════════════════════════════════════════════════
#  TRIGGER PREDICTION (Cloud Run)
# ══════════════════════════════════════════════════════════════

# P298: app chạy TRÊN MÁY NHÀ (chay_may.py) thì gọi dự đoán ở đó — không đánh thức
# Cloud Run (tốn tiền). App trong máy không trả lời / lỗi thì gọi Cloud Run như cũ.
# Không cần sửa .env: không có app trong máy thì mọi thứ y như trước.
APP_MAY_URL = os.environ.get('APP_MAY_URL', 'http://127.0.0.1:8080').strip().rstrip('/')


def _phien(qua_proxy: bool) -> requests.Session:
    s = requests.Session()
    s.trust_env = qua_proxy          # gọi 127.0.0.1 thì KHÔNG đi qua proxy hệ thống
    return s


def _app_may_song() -> bool:
    """/whoami trả JSON có 'ip_may_chu_thay' = app Bingo18 của mình đang chạy.
    P298c: KHÔNG dùng /healthz — nó truy vấn DB, máy nhà hay chập chờn SSL tới Supabase
    thì quá 5 giây -> tưởng app chết -> 20/11 chiều watcher cứ gọi Cloud Run."""
    if not APP_MAY_URL:
        return False
    try:
        r = _phien(False).get(f"{APP_MAY_URL}/whoami", timeout=10)
        return r.status_code == 200 and 'ip_may_chu_thay' in (r.json() or {})
    except Exception:
        return False


def trigger_prediction():
    """Gọi app tạo dự đoán mới: app trong máy nếu đang chạy, không thì Cloud Run."""
    dich = []
    if _app_may_song():
        dich.append(('may nha', APP_MAY_URL, 120, False))
    cloud = CLOUD_RUN_URL.strip().rstrip('/')
    if cloud and cloud != APP_MAY_URL:
        dich.append(('Cloud Run', cloud, 30, True))
    for ten, url, cho, qua_proxy in dich:
        try:
            r = _phien(qua_proxy).post(
                f"{url}/api/trigger-prediction",
                headers={"X-Trigger-Secret": TRIGGER_SECRET},
                timeout=cho,
            )
            if r.status_code == 200:
                logger.info("🤖 Trigger prediction (%s) ✅", ten)
                return True
            logger.warning("Trigger prediction (%s) HTTP %d: %s", ten, r.status_code, r.text[:100])
        except Exception as e:
            logger.warning("Trigger prediction (%s) lỗi: %s", ten, e)
    return False


# ══════════════════════════════════════════════════════════════
#  TELEGRAM
# ══════════════════════════════════════════════════════════════

# ══════════════════════════════════════════════════════════════
#  TIN MỖI KỲ (P260) — một tin duy nhất ngay khi có kỳ mới:
#  kết quả · THẮNG/THUA · chuỗi W/L · 🔁 ra lại · 🔮 dự đoán kỳ tới
#  Trước đây là 3 tin/kỳ (kết quả thô ở đây, THẮNG/THUA ở Cloud Run, nhắc 2 phút
#  ở đây) + tin "bộ ra lại" riêng ~73% số kỳ. Gửi từ watcher vì nó biết kỳ mới
#  sớm nhất và không phụ thuộc Cloud Run đang kẹt hay không.
# ══════════════════════════════════════════════════════════════
_SIZE_VI = {'NHO': 'NHỎ', 'HOA': 'HÒA', 'LON': 'LỚN'}


def _cat(nums) -> str:
    s = sum(nums)
    return 'NHO' if s <= 9 else ('HOA' if s <= 11 else 'LON')


def _mo_ta(nums) -> str:
    """'2·3·6 (11 HÒA)'"""
    return f"{'·'.join(str(n) for n in nums)} ({sum(nums)} {_SIZE_VI[_cat(nums)]})"


def doc_du_lieu_tin_ky(conn, dn: int) -> dict:
    """Mọi thứ tin kỳ #dn cần. SQL thuần (không jsonb) để test chạy được trên SQLite."""
    cur = conn.cursor()
    cur.execute("SELECT draw_number, numbers FROM draw_history WHERE draw_number <= %s "
                "ORDER BY draw_number DESC LIMIT %s", (dn, lap_lai.LAPLAI_ALERT_GAP + 12))
    ky = lap_lai.rows_to_ky(cur.fetchall())
    # dự đoán cho kỳ này + 2 kỳ tới — mỗi kỳ lấy dòng mới nhất; hiện win_prob (đã
    # hiệu chỉnh, P247), lùi về confidence nếu chưa có
    cur.execute("SELECT draw_number, predicted_numbers, win_prob, confidence, id FROM predictions "
                "WHERE draw_number BETWEEN %s AND %s ORDER BY draw_number, id DESC", (dn, dn + 2))
    du = {}
    for d, pn, wp, cf, _id in cur.fetchall():
        if d not in du:
            du[int(d)] = (lap_lai.parse_bo(pn), wp if wp is not None else cf)
    # chuỗi W/L 7 kỳ trước: so SIZE dự đoán với SIZE thật — không phụ thuộc
    # prediction_results (Cloud Run ghi, có thể chưa kịp khi DB chậm)
    cur.execute("SELECT p.draw_number, p.predicted_numbers, d.numbers, p.id FROM predictions p "
                "JOIN draw_history d ON d.draw_number = p.draw_number "
                "WHERE p.draw_number < %s ORDER BY p.draw_number DESC, p.id DESC LIMIT 40", (dn,))
    seen = {}
    for d, pn, nums, _id in cur.fetchall():
        if d in seen:
            continue
        a, b = lap_lai.parse_bo(pn), lap_lai.parse_bo(nums)
        if len(a) == 3 and len(b) == 3:
            seen[d] = (_cat(a) == _cat(b))
        if len(seen) >= 7:
            break
    out = {'ky': ky, 'du_doan': du, 'trail': [seen[d] for d in sorted(seen)]}
    # P299: "các lần trước bộ này ra, kỳ ngay sau có về Tổng 4 / 17 / trip nào" — lỗi gì
    # cũng chỉ bỏ phần này, tin kỳ vẫn gửi đủ phần còn lại
    if sau_bo.bat():
        try:
            _BO_NHO_KY.cap_nhat(cur)
            b = (_BO_NHO_KY.ky.get(dn) or (None,))[0] or next((b for d, b, _ in ky if d == dn), None)
            if b:
                out['sau_bo'] = _BO_NHO_KY.tin(b, dn)
        except Exception as e:
            logger.warning("tin ky #%s: phan 'sau bo' loi (%s) — bo qua", dn, e)
            try:
                conn.rollback()
            except Exception:
                pass
    cur.close()
    return out


_BO_NHO_KY = sau_bo.BoNhoKy()


def dong_do_tre(tre, nguon_phu: bool = False) -> list:
    """P307: dòng nói tin này gửi sau giờ quay bao lâu + có lấy từ nguồn phụ không.
    tre = gio_ky.tre_tin(...) -> (giờ quay 'HH:MM', phút trễ) | None."""
    dong = []
    if tre:
        gio, ph = tre
        if ph > 2 * _DRAW_INTERVAL:
            dong.append(f"⚠️ <b>TIN TRỄ {ph} phút</b> (~{ph // _DRAW_INTERVAL} kỳ) — kỳ quay lúc {gio}")
        else:
            dong.append(f"⏱ Kỳ quay {gio} · tin gửi sau {ph} phút")
    if nguon_phu:
        dong.append("⚠️ Lấy từ nguồn phụ (vietlott.vn không trả lời) — có thể trễ hơn Vietlott")
    return dong


def soan_tin_ky(dn: int, nums, dl: dict, tre=None, nguon_phu: bool = False):
    """Trả (HTML, info_ra_lai|None)."""
    bo = tuple(sorted(int(x) for x in nums))
    du = dl['du_doan']
    pred = du.get(dn)
    dong = []
    if pred and len(pred[0]) == 3:
        thang = (_cat(pred[0]) == _cat(bo))
        dong.append(f"{'✅' if thang else '❌'} <b>KỲ #{dn} — {'THẮNG' if thang else 'THUA'}</b>")
        dong.append(f"Kết quả <b>{_mo_ta(bo)}</b> · Dự đoán {_mo_ta(pred[0])} · Khớp {len(set(pred[0]) & set(bo))}/3")
        trail = (dl.get('trail') or []) + [thang]
        dong.append('  '.join('✅' if w else '❌' for w in trail[-8:]) + '  ← kỳ này')
    else:
        dong.append(f"🎯 <b>KỲ #{dn}</b> — không có dự đoán cho kỳ này")
        dong.append(f"Kết quả <b>{_mo_ta(bo)}</b>")
    dong.extend(dong_do_tre(tre, nguon_phu))     # P307
    if len(set(bo)) == 1:
        dong.insert(0, f"🎰🎰🎰 <b>TRIPLE {bo[0]}-{bo[0]}-{bo[0]}</b> (1/36 ≈ 2,8%/kỳ) 🎰🎰🎰")
    info = lap_lai.ra_lai_cua_ky(dl['ky'], dn)
    if info:
        dong.append(lap_lai.dong_ra_lai(info))
    dong.extend(dl.get('sau_bo') or [])          # P299
    toi = [(d, du[d]) for d in (dn + 1, dn + 2) if d in du and len(du[d][0]) == 3]
    if toi:
        for i, (d, (pn, wp)) in enumerate(toi):
            conf = f" · {float(wp) * 100:.0f}%" if wp is not None else ''
            dong.append(f"{'🔮 Kỳ tới' if i == 0 else '     Kỳ sau'} <b>#{d}</b>: <b>{_mo_ta(pn)}</b>{conf}")
    else:
        dong.append("🔮 Kỳ tới: chưa có dự đoán (Cloud Run chưa trả)")
    return '\n'.join(dong), info


def _ghi_nhat_ky_tin(conn, muc: list):
    try:
        cur = conn.cursor()
        lap_lai.ghi_nhat_ky(cur, muc)
        conn.commit()
        cur.close()
    except Exception as e:
        logger.warning("nhat ky tin ky: %s", e)
        try:
            conn.rollback()
        except Exception:
            pass


# ══════════════════════════════════════════════════════════════
#  CẢNH BÁO KẸT (P307): trong giờ quay mà quá CANH_BAO_KET_PHUT phút không có kỳ mới
#  thì NÓI RA bằng Telegram (trước đây chỉ ghi sync.log — watcher chạy ẩn, không ai
#  đọc, tin kỳ đến trễ 2-3 kỳ mà không biết vì sao). Chỉ dùng bộ nhớ trong tiến trình,
#  nên vẫn báo được khi Supabase chết.
# ══════════════════════════════════════════════════════════════
CANH_BAO_KET_PHUT = int(os.environ.get('CANH_BAO_KET_PHUT') or 10)   # 1 kỳ = 6 phút + dung sai
BAO_LAI_KET_PHUT  = 30                                                # còn kẹt: nhắc lại mỗi 30 phút


def _gio_vn(t) -> str:
    return (t + gio_ky.LECH_VN).strftime('%H:%M')


def tao_trang_thai_ket(bay_gio=None) -> dict:
    return {'co_ky_luc': bay_gio or datetime.now(timezone.utc).replace(tzinfo=None),
            'bao_luc': None, 'da_bao': False, 'last_id': None}


def canh_bao_ket_ky(ket: dict, bay_gio=None) -> bool:
    """Gọi mỗi vòng watcher. True nếu vừa gửi cảnh báo."""
    now = bay_gio or datetime.now(timezone.utc).replace(tzinfo=None)
    phut = gio_ky.phut_khong_co_ky(now, ket['co_ky_luc'])
    if phut < CANH_BAO_KET_PHUT:
        return False
    if ket['bao_luc'] and (now - ket['bao_luc']).total_seconds() < BAO_LAI_KET_PHUT * 60:
        return False
    dong = [f"⚠️ <b>Chưa có kỳ mới {phut} phút</b>"
            + (f" (kẹt ở #{ket['last_id']})" if ket.get('last_id') else '')
            + f" — kỳ nào cũng cách nhau 6 phút, đã lỡ ~{phut // _DRAW_INTERVAL} kỳ"]
    n = _VL_LOI['lien_tiep']
    if n >= LOI_MANG_LAM_MOI:
        tu = datetime.fromtimestamp(_VL_LOI['tu'], timezone.utc).replace(tzinfo=None)
        dong.append(f"vietlott.vn không trả lời {n} lần liên tiếp (từ {_gio_vn(tu)}) — nhiều khả năng "
                    f"IP nhà bị chặn / mạng lỗi. Có thể đặt VIETLOTT_PROXY trong .env.")
    else:
        dong.append("vietlott.vn vẫn trả lời nhưng chưa thấy kỳ mới (Vietlott đăng chậm, hoặc "
                    "watcher đang bận).")
    if _tg_html('\n'.join(dong)):
        ket['bao_luc'] = now
        ket['da_bao'] = True
        return True
    return False


def ghi_nhan_co_ky(ket: dict, dn, bay_gio=None) -> None:
    """Gọi khi vừa chèn được kỳ mới: báo hết kẹt (nếu đã báo kẹt) rồi đặt lại mốc."""
    now = bay_gio or datetime.now(timezone.utc).replace(tzinfo=None)
    if ket.get('da_bao'):
        phut = gio_ky.phut_khong_co_ky(now, ket['co_ky_luc'])
        _tg_html(f"✅ <b>Đã có kỳ mới #{dn}</b> sau {phut} phút kẹt — watcher chạy lại bình thường.")
    ket.update(co_ky_luc=now, bao_luc=None, da_bao=False, last_id=dn)


# ══════════════════════════════════════════════════════════════
#  HÀNG ĐỢI GỬI LẠI (P263): tin Telegram gửi hỏng được lưu xuống đĩa và thử lại
#  mỗi vòng watcher, tối đa _TIN_CHO_MAX_LAN lần. Trước đây tin hỏng là mất hẳn
#  (~12 tin/ngày khi mạng chập chờn).
# ══════════════════════════════════════════════════════════════
_TIN_CHO_FILE    = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'tin_cho_gui.json')
_TIN_CHO_MAX_LAN = 5


def _doc_tin_cho() -> list:
    try:
        with open(_TIN_CHO_FILE, encoding='utf-8') as f:
            v = json.load(f)
        return v if isinstance(v, list) else []
    except Exception:
        return []


def _luu_tin_cho(hang: list):
    try:
        tmp = _TIN_CHO_FILE + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(hang, f, ensure_ascii=False)
        os.replace(tmp, _TIN_CHO_FILE)
    except Exception as e:
        logger.warning("khong luu duoc hang doi tin: %s", e)


def _xep_tin_cho(text: str, dn: int, info, nguon: str):
    hang = _doc_tin_cho()
    hang.append({'text': text, 'dn': dn, 'info': info, 'nguon': nguon, 'lan': 1})
    _luu_tin_cho(hang)


def thu_gui_lai_tin_cho(conn=None) -> int:
    """Thử gửi lại các tin trong hàng đợi. Trả số tin gửi được."""
    hang = _doc_tin_cho()
    if not hang:
        return 0
    con_lai, da_gui = [], 0
    for m in hang:
        if _tg_html(m['text']):
            da_gui += 1
            if conn is not None:
                _ghi_nhat_ky_tin(conn, [lap_lai.muc_nhat_ky(m['dn'], m.get('info'), True, 'retry')])
            logger.info("gui lai tin ky #%s thanh cong (lan %d)", m['dn'], m['lan'] + 1)
        elif m['lan'] + 1 < _TIN_CHO_MAX_LAN:
            m['lan'] += 1
            con_lai.append(m)
        else:
            logger.error("bo tin ky #%s sau %d lan gui hong", m['dn'], _TIN_CHO_MAX_LAN)
    _luu_tin_cho(con_lai)
    return da_gui


def gui_tin_ky(conn, draw: dict, nguon: str = 'watcher') -> bool:
    """Gửi tin cho kỳ vừa chèn và ghi nhật ký (P245 đối chiếu). Soạn hỏng thì
    vẫn gửi tin tối thiểu (kết quả) chứ không im lặng."""
    dn = int(draw['draw_id'])
    info = None
    tre = gio_ky.tre_tin(dn, datetime.now(timezone.utc).replace(tzinfo=None))      # P307
    phu = draw.get('nguon_du_lieu') == 'phu'
    try:
        dl = doc_du_lieu_tin_ky(conn, dn)
        tin, info = soan_tin_ky(dn, draw['numbers'], dl, tre=tre, nguon_phu=phu)
    except Exception as e:
        logger.warning("tin ky #%s: khong soan duoc (%s) — gui tin toi thieu", dn, e)
        try:
            conn.rollback()
        except Exception:
            pass
        nums = sorted(int(x) for x in draw['numbers'])
        tin = '\n'.join([f"🎯 <b>KỲ #{dn}</b>", f"Kết quả <b>{_mo_ta(nums)}</b>"] + dong_do_tre(tre, phu))
    ok = _tg_html(tin)
    if not ok:
        _xep_tin_cho(tin, dn, info, nguon)
    _ghi_nhat_ky_tin(conn, [lap_lai.muc_nhat_ky(dn, info, ok, nguon)])
    logger.info("Tin ky #%d %s%s", dn, 'gui OK' if ok else 'GUI HONG', ' (ra lai)' if info else '')
    return ok


def gui_tin_bat_kip(conn, draws: list):
    """Watcher vừa gián đoạn, chèn nhiều kỳ một lúc: MỘT tin tóm tắt các kỳ cũ
    (kèm 🔁 nếu ra lại, 🎰 nếu trip) + tin đầy đủ cho kỳ mới nhất."""
    cu, moi = draws[:-1], draws[-1]
    dong = [f"⏩ <b>Bắt kịp {len(draws)} kỳ</b> (watcher vừa gián đoạn)"]
    muc = []
    for d in cu:
        dn = int(d['draw_id'])
        nums = sorted(int(x) for x in d['numbers'])
        info = None
        try:
            info = lap_lai.ra_lai_cua_ky(doc_du_lieu_tin_ky(conn, dn)['ky'], dn)
        except Exception as e:
            logger.debug("bat kip #%s: %s", dn, e)
            try:
                conn.rollback()
            except Exception:
                pass
        dong.append(f"#{dn}: {_mo_ta(nums)}"
                    + (f" 🔁 sau {info['cach']} kỳ" if info else '')
                    + (' 🎰' if len(set(nums)) == 1 else ''))
        muc.append((dn, info))
    ok = _tg_html('\n'.join(dong))
    if not ok:
        _xep_tin_cho('\n'.join(dong), int(moi['draw_id']), None, 'watcher_bat_kip')
    _ghi_nhat_ky_tin(conn, [lap_lai.muc_nhat_ky(dn, info, ok, 'watcher_bat_kip') for dn, info in muc])
    gui_tin_ky(conn, moi)


def check_and_alert_hot_combo(conn, draw: dict, alerted: dict):
    """
    Sau mỗi insert, kiểm tra xem bộ số vừa ra đã ra ≥3 lần hôm nay chưa.
    Nếu có và chưa alert hôm nay → gửi Telegram + ghi nhớ để tránh spam.
    alerted: dict keyed by (date_vn, combo_key) → True
    """
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return

    nums = draw['numbers']
    # sort để canonical key (3-4-4 == 4-3-4)
    combo_key = "-".join(str(n) for n in sorted(nums))

    try:
        cur = conn.cursor()
        # Count occurrences of any permutation of this multiset today
        sorted_nums = sorted(nums)
        cur.execute("""
            SELECT COUNT(*) FROM draw_history
            WHERE (SELECT array_agg(x::int ORDER BY x::int)
                   FROM jsonb_array_elements_text(numbers::jsonb) AS x)
                  = %s::int[]
              AND (draw_time AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
                  = (NOW() AT TIME ZONE 'Asia/Ho_Chi_Minh')::date
        """, (sorted_nums,))
        row = cur.fetchone()
        cur.close()
        count = row[0] if row else 0
    except Exception as e:
        logger.warning(f"check_hot_combo query: {e}")
        conn.rollback()
        return

    if count < 3:
        return

    # Dùng ngày VN làm key để auto-reset hàng ngày
    date_vn = datetime.now(timezone.utc).astimezone(
        ZoneInfo('Asia/Ho_Chi_Minh')
    ).strftime('%Y-%m-%d')
    alert_key = (date_vn, combo_key)

    if alerted.get(alert_key):
        return  # đã alert rồi, bỏ qua

    alerted[alert_key] = True
    nums_str = " - ".join(str(n) for n in nums)
    total = sum(nums)
    cat   = 'NHO' if total <= 9 else ('HOA' if total <= 11 else 'LON')
    fire  = '🔥' * min(count - 2, 3)
    msg = (
        f"{fire} BỘ NÓNG HÔM NAY {fire}\n"
        f"🎯 {nums_str} ra lần thứ {count} hôm nay!\n"
        f"📊 Tổng {total} | {cat}\n"
        f"⚠️ Xác suất ra lại tiếp theo tăng cao — theo dõi sát!"
    )
    try:
        requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT, "text": msg},
            timeout=5
        )
        logger.info(f"🔥 Hot combo alert: {combo_key} ×{count} hôm nay")
    except Exception as e:
        logger.warning(f"Telegram hot_combo: {e}")


def _tg_send(text: str) -> bool:
    """Gửi tin nhắn Telegram đơn giản (plain text). Trả True nếu Telegram nhận."""
    global _tg_last_sent
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return False
    gap = _MIN_TG_INTERVAL - (time.time() - _tg_last_sent)
    if gap > 0:
        time.sleep(gap)
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT, "text": text},
            timeout=5,
        )
        _tg_last_sent = time.time()
        if not r.ok:
            _bao_loi_tg('text', r)
        return bool(r.ok)
    except Exception as e:
        logger.warning(f"Telegram send: {e}")
        return False


def _bao_loi_tg(kieu: str, r) -> None:
    """P298d: Telegram trả lỗi HTTP (401 = token sai/đã thu hồi, 400 = chat_id sai...) trước
    đây bị nuốt im lặng — 20/11 đổi token lúc ~12:15, 37 tin hỏng mà sync.log không có dòng nào.
    Chỉ ghi mã + mô tả của Telegram (không có token)."""
    try:
        mo_ta = (r.json() or {}).get('description', '')
    except Exception:
        mo_ta = (getattr(r, 'text', '') or '')[:120]
    goi_y = ' -> TOKEN SAI hoac da thu hoi: sua TELEGRAM_BOT_TOKEN trong .env roi chay lai watcher' \
        if r.status_code == 401 else ''
    logger.warning("Telegram %s HTTP %d: %s%s", kieu, r.status_code, mo_ta, goi_y)


def _tg_html(text: str) -> bool:
    """Gửi tin nhắn Telegram với HTML formatting. Trả True nếu Telegram nhận."""
    global _tg_last_sent
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return False
    gap = _MIN_TG_INTERVAL - (time.time() - _tg_last_sent)
    if gap > 0:
        time.sleep(gap)
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": TELEGRAM_CHAT, "text": text, "parse_mode": "HTML"},
            timeout=5,
        )
        _tg_last_sent = time.time()
        if r.ok:
            return True
        _bao_loi_tg('html', r)
        import re as _re
        return _tg_send(_re.sub(r'<[^>]+>', '', text))
    except Exception as e:
        logger.warning(f"Telegram html: {e}")
        return False


def check_size_streak(conn, alerted_streak: dict):
    """
    #4 — Alert khi chuỗi size (NHO/HOA/LON) ra ≥4 lần liên tiếp.
    alerted_streak: {streak_key: True} — tự reset khi streak vỡ.
    """
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT size_category FROM draw_history
            ORDER BY draw_number DESC LIMIT 6
        """)
        rows = [r[0] for r in cur.fetchall()]
        cur.close()
    except Exception as e:
        logger.warning(f"check_size_streak query: {e}")
        return

    if not rows:
        return

    # Đếm chuỗi đầu tiên (mới nhất)
    current = rows[0]
    streak  = 1
    for sz in rows[1:]:
        if sz == current:
            streak += 1
        else:
            break

    streak_key = f"{current}_{streak}"

    # Reset các key cũ của size này nếu streak vỡ
    for k in list(alerted_streak.keys()):
        if k.startswith(current + "_") and k != streak_key:
            del alerted_streak[k]

    # P259: báo ở 5, 8, 12 — không báo lại ở mọi độ dài 4, 5, 6, 7...
    if streak not in (5, 8, 12) or alerted_streak.get(streak_key):
        return

    alerted_streak[streak_key] = True
    sz_emoji = {"NHO": "🟢", "HOA": "🟡", "LON": "🔴"}.get(current, "⚪")
    msg = (
        f"📊 CHUỖI SIZE #{streak} liên tiếp!\n"
        f"{sz_emoji} {current} × {streak} kỳ liên tiếp\n"
        f"⚠️ Xác suất đảo chiều sang kỳ tới tăng dần!"
    )
    _tg_send(msg)
    logger.info("📊 Size streak alert: %s ×%d", current, streak)


def check_system_health_alert(conn, sh_alerted: dict):
    """Alert khi system health thay đổi sang warn/bad dựa trên WR50."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return
    now = time.time()
    if now - sh_alerted.get('last_check', 0) < 1800:  # check mỗi 30 phút
        return
    sh_alerted['last_check'] = now
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT COALESCE(is_win_size, is_win, FALSE)
            FROM prediction_results ORDER BY id DESC LIMIT 50
        """)
        rows = [bool(r[0]) for r in cur.fetchall()]
        cur.close()
    except Exception as e:
        logger.warning("check_system_health_alert: %s", e)
        return
    if len(rows) < 20:
        return
    wr50 = sum(rows) / len(rows)
    status = 'BAD' if wr50 < 0.30 else ('WARN' if wr50 < 0.34 else 'GOOD')
    prev   = sh_alerted.get('status', 'GOOD')
    if status == prev:
        return
    sh_alerted['status'] = status
    if status == 'GOOD':
        _tg_html(f"✅ <b>System Health phục hồi</b>\nWR 50 kỳ: <b>{wr50*100:.1f}%</b> ≥ 34%")
        logger.info("System health recovered: WR50=%.1f%%", wr50 * 100)
    else:
        icon = '❌' if status == 'BAD' else '⚠️'
        msg  = 'Cần kiểm tra model ngay!' if status == 'BAD' else 'Đang dưới baseline, theo dõi.'
        _tg_html(
            f"{icon} <b>System Health: {status}</b>\n"
            f"WR 50 kỳ: <b>{wr50*100:.1f}%</b>\n{msg}"
        )
        logger.info("System health %s: WR50=%.1f%%", status, wr50 * 100)


_drought_history_cache: dict = {}  # {latest_draw_number: history_list}

def check_pair_triple_drought(conn, drought_alerted: dict):
    """Alert khi triple hoặc pair chưa ra trong nhiều kỳ liên tiếp (GAN RA)."""
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return
    try:
        import json as _j
        cur = conn.cursor()
        cur.execute("""
            SELECT draw_number, numbers FROM draw_history
            ORDER BY draw_number DESC LIMIT 120
        """)
        raw_rows = cur.fetchall()
        cur.close()
        _latest_draw_num = raw_rows[0][0] if raw_rows else None
        rows = [r[1] for r in raw_rows]

        def parse(raw):
            if isinstance(raw, list): return [int(x) for x in raw]
            return [int(x) for x in _j.loads(raw)]

        # Đếm kỳ liên tiếp gần nhất KHÔNG có triple / pair
        triple_drought = pair_drought = 0
        for raw in rows:
            nums = parse(raw)
            from collections import Counter as _C
            mc = max(_C(nums).values())
            if mc == 3:
                break
            triple_drought += 1
        for raw in rows:
            nums = parse(raw)
            from collections import Counter as _C
            mc = max(_C(nums).values())
            if mc >= 2:
                break
            pair_drought += 1

        # ── Tìm triple lạnh nhất (chưa ra lâu nhất) ──────────────
        # Cache 2000-row history by latest draw_number — only re-query when a new draw arrives
        if _latest_draw_num not in _drought_history_cache:
            cur2 = conn.cursor()
            cur2.execute("""
                SELECT draw_number, numbers FROM draw_history
                ORDER BY draw_number DESC LIMIT 2000
            """)
            _drought_history_cache.clear()
            _drought_history_cache[_latest_draw_num] = [(r[0], parse(r[1])) for r in cur2.fetchall()]
            cur2.close()
        history = _drought_history_cache[_latest_draw_num]

        triples_all = [(v, v, v) for v in range(1, 7)]
        triple_last_seen = {}  # value → draws ago
        max_dn = history[0][0] if history else 0
        for v in range(1, 7):
            last = next(
                (max_dn - dn for dn, nums in history if nums[0] == nums[1] == nums[2] == v),
                9999
            )
            triple_last_seen[v] = last

        coldest_triple_val = max(triple_last_seen, key=triple_last_seen.get)
        coldest_ago        = triple_last_seen[coldest_triple_val]
        coldest_str        = f"{coldest_triple_val}·{coldest_triple_val}·{coldest_triple_val}"
        coldest_s          = coldest_triple_val * 3
        coldest_size       = 'NHO' if coldest_s <= 9 else 'LON'

        # Bảng tất cả 6 triples với số kỳ vắng mặt
        triple_table = "  ".join(
            f"{v}·{v}·{v}({triple_last_seen[v]}k)" for v in range(1, 7)
        )

        # ── TRIPLE drought ─────────────────────────────────────
        for threshold in (50, 80):
            key = f'triple_d{threshold}'
            if triple_drought >= threshold:
                if not drought_alerted.get(key):
                    drought_alerted[key] = True
                    _tg_html(
                        f"⚠️  <b>TRIPLE CHUA RA {triple_drought} KY!</b>\n"
                        f"────────────────────\n"
                        f"🎯  Goi y choi:  <b>{coldest_str}</b>  ({coldest_size})  — vang <b>{coldest_ago} ky</b>\n"
                        f"────────────────────\n"
                        f"Tat ca 6 triple (vang mat):\n"
                        f"{triple_table}"
                    )
                    logger.info("Triple drought alert: %d ky — coldest: %s (%d k)",
                                triple_drought, coldest_str, coldest_ago)
            else:
                drought_alerted.pop(key, None)  # reset khi triple da ra

        # ── PAIR drought ───────────────────────────────────────
        for threshold in (9,):   # P259: chỉ báo 1 lần ở 9 kỳ (TB 2.4 kỳ/lần)
            key = f'pair_d{threshold}'
            if pair_drought >= threshold:
                if not drought_alerted.get(key):
                    drought_alerted[key] = True
                    _tg_html(
                        f"⚠️  <b>BO DOI CHUA RA {pair_drought} KY!</b>\n"
                        f"────────────────────\n"
                        f"Trung binh 2.4 ky/lan — dang kho han\n"
                        f"Xac suat co bo doi ky tiep: ~42%"
                    )
                    logger.info("Pair drought alert: %d ky", pair_drought)
            else:
                drought_alerted.pop(key, None)

    except Exception as e:
        logger.warning("check_pair_triple_drought: %s", e)


def check_cold_numbers(conn, cold_alerted: dict):
    """
    #6 — Alert khi một số (1-6) không xuất hiện trong ≥30 kỳ liên tiếp.
    cold_alerted: {num: last_alert_draw} để tránh spam.
    """
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT:
        return
    try:
        cur = conn.cursor()
        cur.execute("""
            SELECT draw_number, numbers FROM draw_history
            ORDER BY draw_number DESC LIMIT 60
        """)
        rows = cur.fetchall()
        cur.close()
    except Exception as e:
        logger.warning(f"check_cold_numbers query: {e}")
        return

    if not rows:
        return

    import json as _json
    latest_draw = rows[0][0]

    # Tìm draw cuối mỗi số xuất hiện
    last_seen: dict = {}
    for draw_number, numbers_raw in rows:
        try:
            nums = _json.loads(numbers_raw) if isinstance(numbers_raw, str) else numbers_raw
        except Exception:
            continue
        for n in nums:
            if n not in last_seen:
                last_seen[n] = draw_number

    for num in range(1, 7):
        seen_at = last_seen.get(num)
        if seen_at is None:
            gap = 60  # không thấy trong 60 kỳ mẫu
        else:
            gap = latest_draw - seen_at

        if gap < 30:
            # Reset alert nếu số đã xuất hiện lại
            cold_alerted.pop(num, None)
            continue

        if num in cold_alerted:
            continue  # P259: mỗi đợt lạnh báo 1 lần; reset khi số ra lại (ở trên)

        cold_alerted[num] = latest_draw
        msg = (
            f"❄️ SỐ LẠNH: {num}\n"
            f"Số {num} chưa ra trong {gap} kỳ liên tiếp!\n"
            f"(kỳ gần nhất: {'#' + str(seen_at) if seen_at else 'không rõ'})\n"
            f"⚠️ Có thể sắp xuất hiện trở lại."
        )
        _tg_send(msg)
        logger.info("❄️ Cold number alert: %d chưa ra %d kỳ", num, gap)


def send_morning_digest(conn):
    """
    #9 — Tóm tắt 24h qua: tổng kỳ, size phân bố, combo nóng, win rate.
    Được gọi từ mode_morning_digest().
    """
    try:
        cur = conn.cursor()

        # Kỳ trong 24h qua (VN)
        cur.execute("""
            SELECT COUNT(*), size_category
            FROM draw_history
            WHERE draw_time >= NOW() - INTERVAL '24 hours'
            GROUP BY size_category
        """)
        size_rows = cur.fetchall()
        total_draws = sum(r[0] for r in size_rows)
        size_dist = {r[1]: r[0] for r in size_rows}

        # Combo nóng 24h
        cur.execute("""
            SELECT numbers, COUNT(*) AS cnt
            FROM draw_history
            WHERE draw_time >= NOW() - INTERVAL '24 hours'
            GROUP BY numbers
            HAVING COUNT(*) >= 2
            ORDER BY cnt DESC LIMIT 5
        """)
        hot_rows = cur.fetchall()

        # Win rate 24h
        cur.execute("""
            SELECT COUNT(*), SUM(CASE WHEN pr.is_win_size THEN 1 ELSE 0 END)
            FROM prediction_results pr
            JOIN draw_history dh ON dh.draw_number = pr.draw_number
            WHERE dh.draw_time >= NOW() - INTERVAL '24 hours'
              AND pr.is_win_size IS NOT NULL
        """)
        wr_row = cur.fetchone()
        cur.close()

        wr_total, wr_wins = (wr_row[0] or 0), (wr_row[1] or 0)
        wr_pct = f"{round(wr_wins/wr_total*100)}%" if wr_total > 0 else "N/A"

        nho = size_dist.get('NHO', 0)
        hoa = size_dist.get('HOA', 0)
        lon = size_dist.get('LON', 0)

        hot_lines = ""
        for numbers_raw, cnt in hot_rows:
            import json as _json
            try:
                nums = _json.loads(numbers_raw) if isinstance(numbers_raw, str) else numbers_raw
            except Exception:
                nums = [numbers_raw]
            hot_lines += f"  🔥 {'-'.join(str(n) for n in nums)} ×{cnt}\n"

        date_vn = datetime.now(timezone.utc).astimezone(
            ZoneInfo('Asia/Ho_Chi_Minh')
        ).strftime('%d/%m/%Y')

        msg = (
            f"☀️ DIGEST SÁNG {date_vn}\n"
            f"{'─'*26}\n"
            f"📊 24h qua: {total_draws} kỳ\n"
            f"  🟢 NHO: {nho} ({round(nho/total_draws*100) if total_draws else 0}%)\n"
            f"  🟡 HOA: {hoa} ({round(hoa/total_draws*100) if total_draws else 0}%)\n"
            f"  🔴 LON: {lon} ({round(lon/total_draws*100) if total_draws else 0}%)\n"
            f"🎯 Win rate: {wr_wins}/{wr_total} = {wr_pct}\n"
        )
        if hot_lines:
            msg += f"🔥 Bộ ra ≥2 lần:\n{hot_lines}"

        _tg_send(msg)
        logger.info("☀️ Morning digest sent")
    except Exception as e:
        logger.warning(f"send_morning_digest: {e}")


def mode_morning_digest():
    """#9 — Chạy 1 lần, gửi digest sáng rồi thoát."""
    conn = get_conn()
    send_morning_digest(conn)
    conn.close()


# ══════════════════════════════════════════════════════════════
#  FILL GAPS (GitHub source)
# ══════════════════════════════════════════════════════════════

# P290: 07/11 Vietlott trả 429 cho trang chi tiết kỳ suốt nhiều giờ (trang chủ vẫn
# bình thường). Mỗi vòng 10 phút watcher hỏi 3 lần, ngủ 20+40+60s = 2 phút — vòng
# lấy kỳ mới bị treo theo, mà hỏi dồn còn kéo dài lệnh chặn. Nay: hỏi 1 lần, gặp 429
# thì nghỉ hẳn phần bù-từ-Vietlott 30 phút. Kỳ thiếu vẫn được bù từ mirror GitHub.
NGHI_SAU_429 = 1800
_VIETLOTT_NGHI = [0.0]   # time.time() đến lúc được hỏi lại


def va_lo_hong_tu_vietlott(conn, khong_co: set, lookback: int = 300,
                           toi_da: int = 10) -> list:
    """Bù kỳ thiếu bằng cách hỏi THẲNG Vietlott, sau khi fill_gaps() đã thử GitHub.

    Vì sao cần: fill_gaps() chỉ lấy từ file GitHub, mà file đó có lỗ hổng
    riêng. Ngày 25/08 nó thiếu #183178-#183217 — nên kỳ #183180 (ra 3-3-3)
    nằm ngoài DB nhiều ngày, và bảng trip báo "333 chưa về 492 kỳ" trong khi
    thực tế mới 88 kỳ. Người dùng nhìn thấy sai, hệ thống không hề biết.

    Vietlott có đủ dữ liệu, và watcher chạy trên máy người dùng nên gọi được
    (Cloud Run bị chặn IP). Đây là nguồn cuối cùng — hết đường này thì kỳ đó
    thật sự không còn ở đâu.

    khong_co: các số kỳ Vietlott đã xác nhận không có (ví dụ #180152). Nhớ lại
    để khỏi hỏi lại mỗi 10 phút mãi mãi. Reset khi watcher khởi động lại —
    chấp nhận được, chỉ tốn vài request một lần.

    toi_da: trần mỗi vòng, để một lỗ hổng lớn không làm treo vòng lặp watch.
    """
    # P308: Vietlott dang nghi (429/loi mang) khong con la ly do bo cuoc — van co nguon phu.
    nghi = time.time() < _VIETLOTT_NGHI[0]
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT MAX(draw_number) FROM {TABLE};")
        row = cur.fetchone()
        if not row or not row[0]:
            return []
        hi = int(row[0])
        lo = hi - lookback

        cur.execute(
            f"SELECT draw_number FROM {TABLE} WHERE draw_number BETWEEN %s AND %s;",
            (lo, hi),
        )
        co = {r[0] for r in cur.fetchall()}
        thieu = [d for d in range(lo, hi + 1) if d not in co and d not in khong_co]
        if not thieu:
            return []

        logger.info("vietlott-gaps: thiếu %d kỳ trong #%d-#%d, hỏi tối đa %d kỳ",
                    len(thieu), lo, hi, toi_da)

        da_bu = []
        phu = {}
        phu_da_hoi = False
        for draw_id in thieu[:toi_da]:
            draw = None if nghi else fetch_detail(draw_id, tries=1)
            tu_phu = False
            if draw == LIMIT or nghi:       # P271: bị giới hạn — KHÔNG blacklist
                if draw == LIMIT:
                    _VIETLOTT_NGHI[0] = time.time() + NGHI_SAU_429
                    nghi = True
                    logger.warning("vietlott-gaps: Vietlott 429/lỗi mạng — nghỉ %d phút rồi hỏi lại "
                                   "(kỳ thiếu vẫn được bù từ GitHub / nguồn phụ)", NGHI_SAU_429 // 60)
                # P308: nguon phu lam cho cuoi cung — chi dung khi Vietlott khong tra duoc
                if not phu_da_hoi:
                    phu_da_hoi = True
                    phu = {r['draw_id']: r for r in fetch_nguon_phu()}
                draw = phu.get(draw_id)
                if not draw:
                    break
                tu_phu = True
            if draw:
                draw['draw_date'] = gio_noi_suy(conn, draw_id) or draw.get('draw_date')
            if draw and insert_draw(conn, draw):
                da_bu.append((draw_id, draw['numbers'], tinh_tong(draw)))
                if tu_phu:
                    _TU_NGUON_PHU[draw_id] = sorted(draw['numbers'])
                logger.info("  ✅ vietlott-gaps #%d %s tổng=%d%s",
                            draw_id, draw['numbers'], tinh_tong(draw), ' (nguồn phụ)' if tu_phu else '')
            else:
                khong_co.add(draw_id)
                logger.warning("  ❌ vietlott-gaps #%d: nguồn không có, sẽ không hỏi lại",
                               draw_id)
            if not tu_phu:
                time.sleep(2.0)    # P290c: 0,35s = 10 request/4 giay -> Vietlott chan 429 nhieu gio (07/11)
        return da_bu
    except Exception as e:
        logger.error("vietlott-gaps lỗi: %s", e)
        try:
            conn.rollback()
        except Exception:
            pass
        return []


def bao_da_bu(da_bu: list, nguon: str = 'Vietlott / nguồn phụ'):
    """Báo Telegram khi vừa bù được kỳ thiếu.

    Watcher chạy bằng pythonw nên KHÔNG có cửa sổ console — log chỉ ghi vào
    file mà người dùng không đọc. Bù kỳ làm đổi số liệu trên bảng (trip 333 từ
    492 xuống 88 chẳng hạn), nên phải nói ra chứ không để im lặng.
    """
    if not da_bu:
        return
    dong = []
    for dn, nums, tong in da_bu:
        nhan = "  🎰 TRIP!" if len(set(nums)) == 1 else ""
        dong.append(f"#{dn}: {'-'.join(str(n) for n in nums)} (tổng {tong}){nhan}")
    _tg_send(
        "🔧 ĐÃ BÙ KỲ THIẾU\n"
        + f"Bù {len(da_bu)} kỳ (#{min(d[0] for d in da_bu)} đến #{max(d[0] for d in da_bu)}) "
        + f"mà DB đang thiếu, lấy từ {nguon}:\n"
        + "\n".join(dong)
        + "\n\nBảng thống kê đã cập nhật lại theo dữ liệu này."
    )


DA_BU_GITHUB: list = []     # P308: ky fill_gaps vua bu tu GitHub (watcher bao 1 tin gom roi xoa)


def fill_gaps(conn, lookback: int = 500) -> int:
    """
    Upsert `lookback` kỳ gần nhất từ GitHub vào DB (safety net khi PC offline).
    Draw_number Vietlott không liên tục nên không dùng sequential gap detection.
    Trả về số kỳ đã insert mới.
    """
    try:
        github_draws = fetch_from_github(limit=lookback)
        if not github_draws:
            logger.warning("fill_gaps: GitHub không trả về dữ liệu")
            return 0

        github_map = {d["draw_number"]: d for d in github_draws}

        cur = conn.cursor()
        cur.execute(
            f"SELECT draw_number FROM {TABLE} WHERE draw_number = ANY(%s)",
            (list(github_map.keys()),),
        )
        already_in_db = set(r[0] for r in cur.fetchall())
        to_insert = {dn: d for dn, d in github_map.items() if dn not in already_in_db}

        if not to_insert:
            return 0

        logger.info("fill_gaps: %d kỳ GitHub chưa có trong DB, đang insert...", len(to_insert))

        # Group by date and sort within each day → assign 6-min offsets
        from collections import defaultdict
        by_date: dict = defaultdict(list)
        for dn, draw in to_insert.items():
            date_str = (draw.get("draw_time") or "")[:10]  # "YYYY-MM-DD"
            by_date[date_str].append((dn, draw))

        # Within each date group, we also need existing DB draws to compute correct offsets
        all_dates = list(by_date.keys())
        date_offsets: dict = {}  # date_str → {draw_number: offset}
        if all_dates:
            cur.execute(
                f"SELECT draw_number, draw_time FROM {TABLE} "
                f"WHERE draw_time::date = ANY(%s::date[]) ORDER BY draw_number",
                (all_dates,),
            )
            existing_by_date: dict = defaultdict(list)
            for dn_ex, dt_ex in cur.fetchall():
                existing_by_date[str(dt_ex)[:10]].append(dn_ex)

            for date_str, items in by_date.items():
                existing_nums = sorted(existing_by_date.get(date_str, []))
                new_nums      = sorted(dn for dn, _ in items)
                all_nums      = sorted(set(existing_nums + new_nums))
                date_offsets[date_str] = {dn: pos for pos, dn in enumerate(all_nums)}

        inserted = 0
        for dn, draw in sorted(to_insert.items()):
            nums = draw["numbers"]
            total = sum(nums)
            cat = "NHO" if total <= 9 else ("HOA" if total <= 11 else "LON")
            date_str = (draw.get("draw_time") or "")[:10]
            draw_time = gio_noi_suy(conn, dn)          # P281: uu tien noi suy tu ky ke ben
            if not draw_time and date_str and date_str in date_offsets and dn in date_offsets[date_str]:
                pos = date_offsets[date_str][dn]
                base = datetime.strptime(date_str, "%Y-%m-%d")
                draw_time = (base + timedelta(minutes=pos * 6)).strftime("%Y-%m-%d %H:%M:%S")
            elif not draw_time:
                draw_time = draw.get("draw_time") or datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
            try:
                cur.execute(
                    f"""
                    INSERT INTO {TABLE}
                        (draw_number, draw_time, numbers, size_category, sum_value, created_at)
                    VALUES (%s, %s, %s, %s, %s, NOW())
                    ON CONFLICT (draw_number) DO NOTHING
                    """,
                    (dn, draw_time, str(nums), cat, total),
                )
                if cur.rowcount > 0:
                    inserted += 1
                    DA_BU_GITHUB.append((dn, list(nums), total))     # P308: bao gom 1 tin sau do
                    logger.info("fill_gaps: insert #%d %s", dn, nums)
            except Exception as e:
                conn.rollback()
                logger.error("fill_gaps insert #%d: %s", dn, e)
                continue
        conn.commit()
        logger.info("fill_gaps: xong, inserted=%d", inserted)
        return inserted
    except Exception as e:
        logger.error("fill_gaps lỗi: %s", e)
        return 0


# ══════════════════════════════════════════════════════════════
#  MODES
# ══════════════════════════════════════════════════════════════

def mode_test():
    conn = get_conn()
    print("✅  Kết nối Supabase thành công!")
    last = get_last_draw_id(conn)
    print(f"✅  Bảng: {TABLE}")
    print(f"✅  Kỳ cuối trong DB: #{last}")

    cur = conn.cursor()
    cur.execute(f"SELECT draw_number, draw_time, numbers, size_category, sum_value FROM {TABLE} ORDER BY draw_number DESC LIMIT 3")
    print("\nCác kỳ mới nhất trong DB:")
    for row in cur.fetchall():
        print(f"  #{row[0]}  {row[1]}  {row[2]}  {row[3]}  tổng={row[4]}")
    conn.close()

    print("\n--- Fetch Vietlott ---")
    results = fetch_homepage()
    if results:
        print(f"✅  Lấy được {len(results)} kỳ từ trang chủ:")
        for r in results:
            print(f"  #{r['draw_id']}  {r['numbers']}  {r.get('size')}  tổng={r.get('total')}")
    else:
        print("❌  Không lấy được từ trang chủ")

    print("\n--- Test trigger Cloud Run ---")
    trigger_prediction()


def mode_bulk():
    conn    = get_conn()
    last_id = get_last_draw_id(conn)
    latest  = get_latest()

    if not latest:
        logger.error("Không lấy được kỳ mới nhất từ Vietlott!")
        conn.close()
        sys.exit(1)

    latest_id = latest['draw_id']
    missing   = latest_id - last_id

    logger.info(f"DB cuối: #{last_id}  |  Vietlott mới nhất: #{latest_id}  |  Cần sync: {missing} kỳ")

    if missing <= 0:
        logger.info("✅  DB đã up-to-date!")
        conn.close()
        return

    if missing > 200:
        logger.warning(f"⚠️  Cần sync {missing} kỳ, sẽ mất khoảng {missing * 2.1 / 60:.1f} phút...")

    ins = skip = err = 0
    for draw_id in range(last_id + 1, latest_id + 1):
        draw = fetch_detail(draw_id)
        if draw == LIMIT:
            logger.error("⛔  Vietlott đang giới hạn tốc độ (429) — dừng ở #%d. Chờ ít nhất 30 phút rồi chạy lại.", draw_id)
            break
        if draw:
            draw['draw_date'] = gio_noi_suy(conn, draw_id) or draw.get('draw_date')
            ok = insert_draw(conn, draw)
            if ok:
                ins += 1
                logger.info(f"  ✅  #{draw_id}  {draw['numbers']}  tổng={tinh_tong(draw)}")
            else:
                skip += 1
        else:
            err += 1
            logger.warning(f"  ❌  #{draw_id}: không fetch được")
        time.sleep(2.0)       # P290c: 0,35s lam Vietlott chan 429

    logger.info(f"\n✅  Bulk sync xong!  inserted={ins}  skipped={skip}  errors={err}")
    conn.close()

    # Sau bulk → trigger prediction ngay
    if ins > 0:
        logger.info("Trigger prediction sau bulk sync...")
        trigger_prediction()


def mode_gaps():
    """Bù các kỳ THIẾU Ở GIỮA bằng cách hỏi thẳng Vietlott.

    mode_bulk chỉ chạy từ MAX(draw_number)+1 trở lên nên không bao giờ chạm
    tới lỗ hổng ở giữa — cùng đúng lỗi mà P206 đã sửa cho /api/sync-github.

    Còn /api/sync-github?fill_gaps=1 thì lấy từ file GitHub, mà file đó cũng
    có lỗ hổng riêng của nó: ngày 25/08 nó thiếu #183178-#183217 và dừng ở
    #183237 trong khi DB đã tới #183262. Những kỳ nằm trong lỗ hổng của CẢ
    HAI thì chỉ Vietlott mới có — tức chỉ chạy được từ máy người dùng, vì
    Vietlott chặn IP của Cloud Run.
    """
    conn = get_conn()
    cur  = conn.cursor()
    cur.execute(f"SELECT MIN(draw_number), MAX(draw_number), COUNT(*) FROM {TABLE};")
    lo, hi, dem = cur.fetchone()
    if not lo:
        logger.error("Bảng rỗng, không có gì để bù.")
        conn.close()
        return

    cur.execute(f"SELECT draw_number FROM {TABLE} WHERE draw_number BETWEEN %s AND %s;", (lo, hi))
    co = {r[0] for r in cur.fetchall()}
    thieu = sorted(set(range(lo, hi + 1)) - co)

    logger.info("Khoảng #%d-#%d, có %d kỳ, THIẾU %d kỳ", lo, hi, dem, len(thieu))
    if not thieu:
        logger.info("✅  Không có lỗ hổng nào.")
        conn.close()
        return

    # Lỗ hổng cũ nhiều năm trước là do nguồn không có, hỏi lại cũng vô ích và
    # mất hàng giờ. Mặc định chỉ bù trong 5000 kỳ gần nhất — đủ phủ mọi thứ
    # bảng thống kê đang hiển thị.
    nguong = max(lo, hi - 5000)
    gan    = [d for d in thieu if d >= nguong]
    xa     = len(thieu) - len(gan)
    if xa:
        logger.info("Bỏ qua %d lỗ hổng cũ hơn #%d (nguồn thường không còn).", xa, nguong)
    if not gan:
        logger.info("✅  Không có lỗ hổng nào trong 5000 kỳ gần nhất.")
        conn.close()
        return

    logger.info("Sẽ hỏi Vietlott %d kỳ: %s", len(gan),
                gan if len(gan) <= 20 else f"{gan[:20]} ... (+{len(gan)-20})")

    ins = skip = err = 0
    for draw_id in gan:
        draw = fetch_detail(draw_id)
        if draw == LIMIT:
            logger.error("⛔  Vietlott đang giới hạn tốc độ (429) — dừng. Chờ ít nhất 30 phút (có lúc vài giờ) rồi chạy lại --mode gaps.")
            break
        if draw:
            draw['draw_date'] = gio_noi_suy(conn, draw_id) or draw.get('draw_date')
            if insert_draw(conn, draw):
                ins += 1
                logger.info("  ✅  #%d  %s  tổng=%d", draw_id, draw['numbers'], tinh_tong(draw))
            else:
                skip += 1
        else:
            err += 1
            logger.warning("  ❌  #%d: Vietlott không trả về (kỳ này có thể không tồn tại)", draw_id)
        time.sleep(2.0)       # P271: chậm lại — 0,35s làm Vietlott chặn 429

    logger.info("\n✅  Bù lỗ hổng xong!  inserted=%d  skipped=%d  errors=%d", ins, skip, err)

    cur.execute(f"SELECT draw_number FROM {TABLE} WHERE draw_number BETWEEN %s AND %s;", (nguong, hi))
    con_lai = sorted(set(range(nguong, hi + 1)) - {r[0] for r in cur.fetchall()})
    logger.info("Còn thiếu trong #%d-#%d: %d kỳ %s", nguong, hi, len(con_lai),
                con_lai if len(con_lai) <= 20 else con_lai[:20])
    conn.close()

    if ins > 0:
        logger.info("Kỳ mới được bù -> chạy sync_predictions để bù dự đoán...")
        _run_sync_predictions(limit=max(50, ins * 2), min_draw=min(gan))


def _run_sync_predictions(limit: int = 50, min_draw: int = 0):
    """Backfill predictions for draws inserted by fill_gaps (runs in daemon thread)."""
    try:
        cmd = [sys.executable, 'sync_predictions.py', '--limit', str(limit)]
        if min_draw > 0:
            cmd += ['--min-draw', str(min_draw)]
        result = subprocess.run(
            cmd,
            capture_output=True, text=True, timeout=300,
        )
        if result.returncode == 0:
            logger.info("sync_predictions backfill OK\n%s", result.stdout[-500:].strip())
        else:
            logger.warning("sync_predictions exit %d\n%s", result.returncode, result.stderr[-300:].strip())
    except Exception as e:
        logger.warning("sync_predictions failed: %s", e)


def mode_watch():
    logger.info(f"👀  Watch mode: fetch mỗi {FETCH_INTERVAL}s, fill_gaps mỗi 600s")
    threading.Thread(target=_canh_gac, daemon=True, name='canh-gac').start()

    FILL_GAPS_INTERVAL    = 600  # 10 phút
    # Số kỳ Vietlott xác nhận không có — nhớ để khỏi hỏi lại mỗi vòng.
    vietlott_khong_co: set = set()
    MISSING_PRED_INTERVAL = 300  # 5 phút — #13 auto-retry missing predictions
    last_fill_time    = 0
    last_missing_time = 0
    hot_combo_alerted: dict = {}  # (date_vn, combo_key) → True; tự reset theo ngày
    streak_alerted:    dict = {}  # streak_key → True
    cold_alerted:      dict = {}  # num → last_alerted_draw_number
    drought_alerted:   dict = {}  # triple_dN / pair_dN → True
    sh_alerted:        dict = {}  # {status, last_check} system health
    conn = None  # persistent connection — reconnect only on error

    _loi_xt = 0   # so lan loi xac thuc DB lien tiep (lui dan, xem khoi except)
    ket = tao_trang_thai_ket()     # P307: canh bao khi qua lau khong co ky moi
    # P308: watcher vua duoc bat lai (watchdog/giam sat) trong luc dang ket -> dem tiep tu luc
    # co ky cuoi, khong dem lai tu 0 (khoi bao "ket 10 phut" lai tu dau moi lan khoi dong).
    _nh = doc_nhip()
    if _nh and _nh.get('ky_moi_luc') and time.time() - float(_nh['ky_moi_luc']) < 2 * 3600:
        ket['co_ky_luc'] = datetime.fromtimestamp(float(_nh['ky_moi_luc']), timezone.utc).replace(tzinfo=None)
    last_vl_gap_time = 0
    while True:
        _NHIP[0] = time.time()
        ghi_nhip(ket.get('last_id'))     # P308: nhip tim cho scripts\\giam_sat_watcher
        try:
            canh_bao_ket_ky(ket)   # P307: chi dung bo nho trong, chay duoc ca khi DB chet
        except Exception as e:
            logger.warning("canh bao ket: %s", e)
        try:
            if conn is None:
                conn = get_conn()
                _loi_xt = 0
            last_id = get_last_draw_id(conn)
            ket['last_id'] = last_id
            new     = get_new_since(last_id)

            thu_gui_lai_tin_cho(conn)   # P263: tin hỏng từ vòng trước
            doi_chieu_nguon_phu(conn)   # P308: ky lay tu nguon phu, Vietlott song lai thi doi chieu

            if new:
                inserted = 0
                last_inserted_id = None
                da_chen = []     # P260: gửi tin sau vòng lặp (1 tin/kỳ, hoặc 1 tin bắt kịp)
                # P175: lô nhiều kỳ = watcher vừa hồi phục sau gián đoạn.
                # Giãn ngược 6 phút/kỳ thay vì dồn hết vào một mốc.
                _stamps = backdate_batch(datetime.now(timezone.utc), len(new))
                now_utc = _stamps[-1].strftime('%Y-%m-%d %H:%M:%S')
                if len(new) > 1:
                    logger.warning("Bat kip %d ky — gian nguoc %d phut/ky tu %s",
                                   len(new), _DRAW_INTERVAL, now_utc)
                for draw, _ts in zip(new, _stamps):
                    draw['draw_date'] = _ts.strftime('%Y-%m-%d %H:%M:%S')
                    ok = insert_draw(conn, draw)
                    if ok:
                        inserted += 1
                        last_inserted_id = draw['draw_id']
                        logger.info(f"  ✅  #{draw['draw_id']} {draw['numbers']} tổng={draw.get('total')} {draw.get('size')} @ {now_utc}")
                        da_chen.append(draw)
                        check_and_alert_hot_combo(conn, draw, hot_combo_alerted)

                # Trigger prediction + announce sau khi có kỳ mới (non-blocking)
                if inserted > 0:
                    _NHIP_KY[0] = time.time()                 # P308
                    ghi_nhan_co_ky(ket, last_inserted_id)     # P307
                    threading.Thread(target=trigger_prediction, daemon=True).start()
                    # P260: tin mỗi kỳ — dự đoán kỳ tới đã có sẵn trong DB từ chu kỳ
                    # trước (hệ thống dự đoán trước 2 kỳ), nên không cần chờ trigger.
                    if len(da_chen) == 1:
                        gui_tin_ky(conn, da_chen[0])
                    else:
                        gui_tin_bat_kip(conn, da_chen)
                    # #4: size streak alert
                    check_size_streak(conn, streak_alerted)
                    # #6: cold number alert
                    check_cold_numbers(conn, cold_alerted)
                    # system health alert (WR50 trend)
                    check_system_health_alert(conn, sh_alerted)
                    # triple/pair drought alert (GAN RA)
                    check_pair_triple_drought(conn, drought_alerted)
            elif _VL_LOI['lien_tiep'] >= LOI_MANG_LAM_MOI:
                # P305: đừng ghi "không có kỳ mới" khi thật ra Vietlott không trả lời
                logger.warning("Vietlott không trả lời (%d lần liên tiếp, từ %s) — kẹt ở #%d, "
                               "nhịp hỏi giãn ra %ds",
                               _VL_LOI['lien_tiep'], time.strftime('%H:%M:%S', time.localtime(_VL_LOI['tu'])),
                               last_id, cho_sau_loi(_VL_LOI['lien_tiep']))
            else:
                logger.info(f"Không có kỳ mới (last=#{last_id})")

            # fill_gaps mỗi 10 phút
            now = time.time()
            if now - last_fill_time >= FILL_GAPS_INTERVAL:
                del DA_BU_GITHUB[:]
                filled = fill_gaps(conn, lookback=100)
                if filled > 0:
                    if DA_BU_GITHUB:
                        bao_da_bu(sorted(DA_BU_GITHUB), nguon='file GitHub')     # P308: 1 tin gom
                    logger.info("fill_gaps: đã bù %d kỳ bị miss — backfill predictions...", filled)
                    threading.Thread(
                        target=_run_sync_predictions,
                        args=(filled + 10,),
                        daemon=True,
                    ).start()

                # GitHub xong vẫn có thể còn lỗ hổng, vì file GitHub có lỗ hổng
                # của chính nó. Hỏi tiếp Vietlott — nguồn cuối cùng.
                da_bu = va_lo_hong_tu_vietlott(conn, vietlott_khong_co)
                if da_bu:
                    bao_da_bu(da_bu)
                    threading.Thread(
                        target=_run_sync_predictions,
                        args=(len(da_bu) + 10, min(d[0] for d in da_bu)),
                        daemon=True,
                    ).start()
                sua_gio_le(conn)       # P281: ky bu bi ghi gio sai (07:00) -> sua
                last_fill_time = now

            # P308: DB thieu ky o giua (ky lo / bi bo qua): hoi lai Vietlott, khong co thi nguon phu,
            # moi 2 phut — khong doi chu ky 10 phut cua fill_gaps. Kiem tra thieu chi la 1 SELECT.
            if now - last_vl_gap_time >= VA_LO_HONG_GIAY:
                last_vl_gap_time = now
                da_bu = va_lo_hong_tu_vietlott(conn, vietlott_khong_co)
                if da_bu:
                    bao_da_bu(da_bu)
                    threading.Thread(
                        target=_run_sync_predictions,
                        args=(len(da_bu) + 10, min(d[0] for d in da_bu)),
                        daemon=True,
                    ).start()

            # #13: auto-retry draws thiếu prediction mỗi 5 phút
            if now - last_missing_time >= MISSING_PRED_INTERVAL:
                try:
                    cur_m = conn.cursor()
                    cur_m.execute("""
                        SELECT COUNT(*), (SELECT MAX(draw_number) - 200 FROM draw_history)
                        FROM draw_history dh
                        LEFT JOIN predictions p ON p.draw_number = dh.draw_number
                        WHERE p.id IS NULL
                          AND dh.draw_number > (SELECT MAX(draw_number) - 200 FROM draw_history)
                    """)
                    row_m = cur_m.fetchone()
                    missing = row_m[0] or 0
                    min_draw_threshold = row_m[1] or 0
                    cur_m.close()
                    if missing > 0:
                        logger.info("#13 auto-retry: %d kỳ thiếu prediction (draw>%d) — sync...",
                                    missing, min_draw_threshold)
                        threading.Thread(
                            target=_run_sync_predictions,
                            args=(missing + 5, min_draw_threshold),
                            daemon=True,
                        ).start()
                except Exception as e:
                    logger.warning("missing_pred check: %s", e)
                last_missing_time = now

        except KeyboardInterrupt:
            logger.info("Dừng (Ctrl+C)")
            if conn:
                conn.close()
            break
        except (psycopg2.OperationalError, psycopg2.InterfaceError) as e:
            logger.error(f"Lỗi kết nối DB, sẽ reconnect: {e}")
            try:
                conn.close()
            except Exception:
                pass
            conn = None
            # Sai mat khau / bi chan (ECIRCUITBREAKER): thu lai moi 10s chi keo dai
            # lenh chan cua Supabase va chan luon Cloud Run. Lui dan toi da 15 phut.
            _l = str(e)
            if any(k in _l for k in ('authentication', 'ECIRCUITBREAKER', 'password', 'ESSLREQUIRED', 'Tenant or user')):
                _loi_xt += 1
                _cho = min(60 * 2 ** (_loi_xt - 1), 900)
                logger.error(f"Loi xac thuc DB lan {_loi_xt} — kiem tra DB_PASSWORD/DB_PORT=6543 trong .env. Cho {_cho}s truoc khi thu lai.")
                _NHIP[0] = time.time() + _cho    # cho co chu dich, khong phai treo
                _het = time.time() + _cho
                while time.time() < _het:        # P308: ngu tung doan 60s va van ghi nhip tim,
                    ghi_nhip(ket.get('last_id'))  # khong thi giam sat tuong watcher chet
                    time.sleep(max(0.0, min(60.0, _het - time.time())))
        except Exception as e:
            logger.error(f"Lỗi: {e}")
            try:
                conn.close()
            except Exception:
                pass
            conn = None

        time.sleep(cho_sau_loi(_VL_LOI['lien_tiep']))


def mode_backfill():
    """
    One-time backfill: recalculate draw_time for ALL existing draws.
    Groups draws by UTC date, sorts by draw_number, assigns 6-min offsets.
    Run once after deploying this fix.
    """
    conn = get_conn()
    cur  = conn.cursor()

    cur.execute(f"SELECT COUNT(*) FROM {TABLE}")
    total = cur.fetchone()[0]
    logger.info("Backfill: %d draws to recalculate", total)

    cur.execute(f"""
        UPDATE {TABLE} SET draw_time = sub.new_time
        FROM (
            SELECT
                draw_number,
                date_trunc('day', draw_time) +
                    (ROW_NUMBER() OVER (
                        PARTITION BY date_trunc('day', draw_time)
                        ORDER BY draw_number
                    ) - 1) * INTERVAL '6 minutes'
                AS new_time
            FROM {TABLE}
        ) sub
        WHERE {TABLE}.draw_number = sub.draw_number
    """)
    updated = cur.rowcount
    conn.commit()
    conn.close()
    logger.info("Backfill complete: %d rows updated", updated)
    print(f"\n✅  Backfill done — {updated} draws recalculated (6-min intervals per day)")


def mode_gha():
    """
    GitHub Actions mode: scrape Vietlott → POST lên Cloud Run (không cần DB trực tiếp).
    Cloud Run đã có DATABASE_URL, tự ghi DB và trigger prediction.
    Chỉ cần CLOUD_RUN_URL + TRIGGER_SECRET — không cần DB_HOST/DB_PASSWORD/etc.
    """
    logger.info("=== GHA mode (v2 via Cloud Run API) ===")

    cloud_url = CLOUD_RUN_URL.rstrip('/')
    headers   = {"X-Trigger-Secret": TRIGGER_SECRET, "Content-Type": "application/json"}

    if not cloud_url or not TRIGGER_SECRET:
        logger.error("CLOUD_RUN_URL hoặc TRIGGER_SECRET chưa cấu hình — exit")
        raise SystemExit(1)

    # ── Bước 1: lấy last draw ID từ Cloud Run
    last_id = 0
    try:
        r = requests.get(f"{cloud_url}/api/last-draw-id", headers=headers, timeout=15)
        if r.status_code == 200:
            last_id = r.json().get("draw_number", 0)
            logger.info("Cloud Run last draw: #%d", last_id)
        else:
            logger.warning("last-draw-id returned %d — dùng last_id=0", r.status_code)
    except Exception as e:
        logger.warning("Không lấy được last draw từ Cloud Run: %s — tiếp tục", e)

    # ── Bước 2: scrape Vietlott
    to_send = []
    now_utc = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    try:
        new_draws = get_new_since(last_id)
        # P175: scraper chỉ đọc được NGÀY (chuỗi 'YYYY-MM-DD'), không có giờ.
        # Dùng thẳng nó thì Postgres hiểu là 00:00 UTC = 07:00 giờ VN, dồn
        # toàn bộ kỳ backfill vào khung 7h. Đã đo: 3.683 kỳ bị đóng dấu sai
        # kiểu này, làm giờ 7-10h phình lên gấp đôi các giờ khác.
        # Giãn ngược 6 phút/kỳ như nhánh watch.
        _stamps = backdate_batch(datetime.now(timezone.utc), len(new_draws))
        for draw, _ts in zip(new_draws, _stamps):
            to_send.append({
                'draw_id':   draw['draw_id'],
                'numbers':   draw['numbers'],
                'draw_date': _ts.strftime('%Y-%m-%d %H:%M:%S'),
            })
        if to_send:
            logger.info("Vietlott: %d kỳ mới", len(to_send))
    except Exception as e:
        logger.warning("vietlott.vn fetch failed: %s — fallback GitHub", e)

    # ── Bước 3: fallback GitHub JSONL
    if not to_send:
        logger.info("Fallback: GitHub JSONL...")
        try:
            gh_draws  = fetch_from_github(limit=30)
            _gh_new   = [d for d in gh_draws if d.get('draw_number', 0) > last_id]
            # P175: draw_time từ GitHub JSONL cũng chỉ có ngày — giãn ngược
            _gh_stamps = backdate_batch(datetime.now(timezone.utc), len(_gh_new))
            for d, _ts in zip(_gh_new, _gh_stamps):
                to_send.append({
                    'draw_id':   d['draw_number'],
                    'numbers':   d['numbers'],
                    'draw_date': _ts.strftime('%Y-%m-%d %H:%M:%S'),
                })
            if to_send:
                logger.info("GitHub fallback: %d kỳ mới", len(to_send))
        except Exception as e:
            logger.warning("GitHub fallback failed: %s", e)

    if not to_send:
        logger.info("Không có kỳ mới.")
        return

    # ── Bước 4: POST lên Cloud Run để ghi DB + trigger prediction (retry 3x)
    import time as _time
    for attempt in range(1, 4):
        try:
            r = requests.post(
                f"{cloud_url}/api/ingest-draws",
                json={"draws": to_send},
                headers=headers,
                timeout=30,
            )
            if r.status_code == 200:
                data = r.json()
                logger.info("GHA sync done — inserted=%d / received=%d",
                            data.get('inserted', 0), data.get('received', 0))
                return
            else:
                logger.warning("ingest-draws attempt %d/3 returned %d: %s",
                               attempt, r.status_code, r.text[:200])
        except Exception as e:
            logger.warning("ingest-draws attempt %d/3 failed: %s", attempt, e)
        if attempt < 3:
            _time.sleep(10 * attempt)
    logger.error("ingest-draws: all 3 attempts failed")
    raise SystemExit(1)


# ══════════════════════════════════════════════════════════════
if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Bingo18 Sync → Supabase')
    p.add_argument('--mode', choices=['test', 'bulk', 'gaps', 'watch', 'backfill', 'gha', 'morning_digest'], default='watch')
    args = p.parse_args()

    print(f"\n{'='*52}")
    print(f"  Bingo18 Sync v4.3 — mode: {args.mode}")
    print(f"  DB: {DB_CONFIG.get('host') or '(via Cloud Run API)'}")
    print(f"  Table: {TABLE}")
    print(f"{'='*52}\n")

    {'test': mode_test, 'bulk': mode_bulk, 'gaps': mode_gaps, 'watch': mode_watch,
     'backfill': mode_backfill, 'gha': mode_gha,
     'morning_digest': mode_morning_digest}[args.mode]()

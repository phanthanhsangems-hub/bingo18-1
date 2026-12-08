"""P281/P283: gio ghi cho ky BU lo hong — ham thuan dung chung watcher va Cloud Run.

Trang chi tiet Vietlott va file GitHub chi co NGAY, khong co gio, nen ky bu tung
bi ghi 00:00 UTC = 07:00 sang gio VN (28/10: 13 ky hien 07:00 xen giua chieu).
"""
from datetime import timedelta

KHOANG_PHUT = 6     # phut giua hai ky


def noi_suy(truoc, sau, dn: int):
    """Gio cho ky `dn` tu ky gan nhat phia truoc / phia sau: (dn, datetime) hoac None."""
    if truoc and sau and sau[1] > truoc[1]:
        return truoc[1] + (sau[1] - truoc[1]) * ((dn - truoc[0]) / (sau[0] - truoc[0]))
    if truoc:
        return truoc[1] + timedelta(minutes=KHOANG_PHUT * (dn - truoc[0]))
    if sau:
        return sau[1] - timedelta(minutes=KHOANG_PHUT * (sau[0] - dn))
    return None


def tim_gio_le(ky: list) -> list:
    """KHONG DUNG NUA (P284: gay lech day chuyen) — giu cho test cu.
    ky: [(dn, datetime)] bat ky thu tu. Ky co gio KHONG tang dan (som hon ky
    truoc no) = gio ghi sai. Tra [(dn, gio_cu, gio_moi)] da noi suy, cu -> moi."""
    ky = sorted(ky)
    sua = []
    for i in range(1, len(ky)):
        if ky[i][1] > ky[i - 1][1]:
            continue
        sau = next((x for x in ky[i + 1:] if x[1] > ky[i - 1][1]), None)
        moi = noi_suy(ky[i - 1], sau, ky[i][0])
        if not moi:
            continue
        sua.append((ky[i][0], ky[i][1], moi))
        ky[i] = (ky[i][0], moi)
    return sua


def sua_gio_le(cur, table: str = 'draw_history', ph: str = '%s', lookback: int = 300) -> list:
    """Doc `lookback` ky gan nhat, dua gio ky lech ve DUNG LICH (P284 — khong con
    dung tim_gio_le). Caller commit (neu can)."""
    cur.execute(f"SELECT draw_number, draw_time FROM {table} ORDER BY draw_number DESC LIMIT {ph}",
                (lookback,))
    sua = sua_theo_lich(cur.fetchall())
    for dn, _, moi in sua:
        cur.execute(f"UPDATE {table} SET draw_time = {ph} WHERE draw_number = {ph}",
                    (moi.strftime('%Y-%m-%d %H:%M:%S'), dn))
    return sua


# ── P284: gio THEO LICH QUAY ────────────────────────────────────────────
# Cach "gio phai tang dan" o tren (P281) GAY HAI: mot ky bi ghi MUON (watcher
# dung roi bat kip — #193682 that 07:06 bi ghi 09:01 ngay 30/10) lam moi ky DUNG
# gio phia sau bi coi la "som hon ky truoc" va bi day len -> ca ngay lech +1h55.
# Lich quay thi co dinh: moi ngay dung 159 ky, ky dau 06:06, cach 6 phut, ky cuoi
# 21:54 (GitHub: 89/90 ngay tu 01/08 dung 159 ky; ngay con lai la GitHub thieu
# ky). Ky dau ngay 28/10/2026 la #193354 -> vi tri trong ngay = (dn - MOC) % 159.
MOC_KY = 193354
KY_MOI_NGAY = 159
# Neo dung tu ngay 03/04/2026 (#160282). 02/04 chi quay 141 ky nen truoc do lech 14
# vi tri. Ky cu hon -> khong sua theo lich.
KY_HIEU_LUC = 160282
# Mot khoi (ngay) chi sua khi co it nhat ngan nay ky DANG dung lich: watcher ghi
# luc phat hien nen ky ghi song luon trung lich; neu sau nay co ngay quay thieu
# ky lam lech neo thi se khong con ky nao trung -> bo qua thay vi sua sai.
KY_DUNG_TOI_THIEU = 2
GIO_KY_DAU_VN = (6, 6)          # 06:06 gio VN
LECH_VN = timedelta(hours=7)
NGUONG_PHUT = 4                 # watcher ghi luc phat hien: tre 0-2 phut la binh thuong


def vi_tri(dn: int) -> int:
    return (dn - MOC_KY) % KY_MOI_NGAY


def khoi(dn: int) -> int:
    """So thu tu 'ngay quay' (khoi 159 ky) cua ky dn."""
    return (dn - MOC_KY) // KY_MOI_NGAY


def gio_lich(dn: int, ngay_vn):
    """Gio UTC (naive) theo lich cua ky dn, biet ngay VN (date) cua no."""
    from datetime import datetime as _dt
    h, m = GIO_KY_DAU_VN
    vn = _dt(ngay_vn.year, ngay_vn.month, ngay_vn.day, h, m) + timedelta(minutes=KHOANG_PHUT * vi_tri(dn))
    return vn - LECH_VN


def sua_theo_lich(ky: list, nguong_phut: int = NGUONG_PHUT) -> list:
    """ky: [(dn, datetime UTC naive)]. Ngay VN cua moi khoi 159 ky = ngay chiem
    da so trong khoi (ky ghi sai gio thuong van cung ngay: 07:00, +1h55...).
    Khoi khong co ngay nao chiem > 1/2, hoac it hon KY_DUNG_TOI_THIEU ky dang
    trung lich (tru khi ngay lien truoc da tin duoc va du 159 ky), thi bo qua.
    Tra [(dn, gio_cu, gio_moi)] cho ky lech lich qua `nguong_phut`."""
    from collections import Counter, defaultdict
    theo_khoi = defaultdict(list)
    for dn, t in ky:
        if t is not None and dn >= KY_HIEU_LUC:
            theo_khoi[khoi(dn)].append((dn, t))
    sua = []
    tin_truoc = None        # (so khoi, ngay) cua khoi lien truoc DA tin duoc va du 159 ky
    for b, ds in sorted(theo_khoi.items()):
        dem = Counter((t + LECH_VN).date() for _, t in ds)
        ngay, n = dem.most_common(1)[0]
        if n * 2 <= len(ds):
            tin_truoc = None
            continue
        dung = sum(1 for dn, t in ds if abs((t - gio_lich(dn, ngay)).total_seconds()) <= nguong_phut * 60)
        # Ngay hom truoc dung neo va du 159 ky (khong quay thieu) -> neo hom nay
        # chac chan con dung, ke ca khi ca ngay bi ghi lech (30/10: 0/159 ky trung lich).
        noi_tiep = tin_truoc is not None and tin_truoc[0] == b - 1 and tin_truoc[1] < ngay
        if dung < KY_DUNG_TOI_THIEU and not noi_tiep:
            tin_truoc = None
            continue
        tin_truoc = (b, ngay) if len(ds) == KY_MOI_NGAY else None
        for dn, t in sorted(ds):
            moi = gio_lich(dn, ngay)
            if abs((t - moi).total_seconds()) > nguong_phut * 60:
                sua.append((dn, t, moi))
    return sua


def gio_cho_ky_bu(dn: int, truoc, sau):
    """Gio cho ky BU dn: theo lich, lay ngay tu ky ke ben CUNG khoi; khong co thi
    noi suy. truoc/sau: (dn, datetime) hoac None."""
    if dn >= KY_HIEU_LUC:
        for ke in (truoc, sau):
            if ke and khoi(ke[0]) == khoi(dn):
                return gio_lich(dn, (ke[1] + LECH_VN).date())
    return noi_suy(truoc, sau, dn)


# ── P297: DỰ ĐOÁN THEO LỊCH khi watcher trễ ─────────────────────────────────
# 20/11 07:00-08:19 máy người dùng mất HTTPS -> DB đứng ở #197019. Vòng dự đoán chỉ
# dự đoán "kỳ cuối trong DB + 2" nên suốt 1 tiếng toàn "already predicted - skip";
# watcher hồi lại thì các kỳ ở giữa đã quay xong -> mất dự đoán 16 kỳ. Lịch quay cố
# định (159 kỳ/ngày, 06:06, 6 phút) cho biết kỳ nào SẮP quay dù DB đang trễ.
from datetime import date as _date, datetime as _datetime

NGAY_MOC = _date(2026, 10, 28)          # ngày VN của MOC_KY
TRE_TOI_DA = 40                         # DB trễ quá 40 kỳ (4 giờ) -> không tin lịch nữa
LECH_LICH_TOI_DA_PHUT = 15              # giờ thật của kỳ cuối lệch lịch quá ngần này -> neo hỏng


def ky_sap_quay(bay_gio_vn) -> int:
    """Kỳ KẾ TIẾP chưa quay theo lịch (giờ quay > bay_gio_vn, datetime giờ VN naive)."""
    dau = MOC_KY + (bay_gio_vn.date() - NGAY_MOC).days * KY_MOI_NGAY
    h, m = GIO_KY_DAU_VN
    phut = (bay_gio_vn.hour * 60 + bay_gio_vn.minute + bay_gio_vn.second / 60) - (h * 60 + m)
    if phut < 0:
        return dau
    i = int(phut // KHOANG_PHUT) + 1
    return dau + i if i < KY_MOI_NGAY else dau + KY_MOI_NGAY


def lich_khop(dn: int, gio_utc, nguong_phut: int = LECH_LICH_TOI_DA_PHUT) -> bool:
    """Giờ ghi THẬT của kỳ dn (UTC naive hoặc chuỗi) có khớp lịch theo neo không.
    Sai = neo hỏng (ví dụ nghỉ Tết làm lệch ngày) -> đừng dùng lịch để đoán kỳ."""
    if dn is None or dn < KY_HIEU_LUC or gio_utc is None:
        return False
    try:
        if isinstance(gio_utc, str):
            gio_utc = _datetime.strptime(gio_utc[:19], '%Y-%m-%d %H:%M:%S')
        if getattr(gio_utc, 'tzinfo', None) is not None:
            gio_utc = gio_utc.replace(tzinfo=None)
        du_kien = gio_lich(dn, NGAY_MOC + timedelta(days=khoi(dn)))
    except Exception:
        return False
    return abs((gio_utc - du_kien).total_seconds()) <= nguong_phut * 60


def ky_can_du_doan(bay_gio_vn, cuoi: int, gio_cuoi_utc, tre_toi_da: int = TRE_TOI_DA):
    """Kỳ cần dự đoán THEO LỊCH khi DB trễ, hoặc None nếu cứ dùng 'cuối + 2' như cũ.

    Bình thường (watcher kịp) lịch cho đúng 'cuối + 2' -> None, không đổi gì.
    DB trễ: dự đoán kỳ ngay SAU kỳ sắp quay (luôn đi trước 1 kỳ như khi bình thường).
    An toàn: neo lịch phải khớp giờ thật của kỳ cuối, và trễ không quá `tre_toi_da`
    kỳ — lịch sai mà vẫn dùng thì sẽ dự đoán vọt lên xa, chặn mọi dự đoán thật."""
    if not cuoi or not lich_khop(cuoi, gio_cuoi_utc):
        return None
    k = ky_sap_quay(bay_gio_vn) + 1
    if k <= cuoi + 2 or k - (cuoi + 2) > tre_toi_da:
        return None
    return k


GIAY_TOI_THIEU = 120     # P298c: còn >= 2 phút trước giờ quay mới dự đoán kỳ sắp quay (vòng chạy ~5-25 giây)


def giay_toi_gio_quay(dn: int, bay_gio_vn) -> float:
    """Số giây từ bay_gio_vn (giờ VN, naive) tới giờ quay theo lịch của kỳ dn (âm = đã quay)."""
    gio_vn = gio_lich(dn, NGAY_MOC + timedelta(days=khoi(dn))) + LECH_VN
    return (gio_vn - bay_gio_vn).total_seconds()


# ── P307: ĐỘ TRỄ CỦA TIN / CẢNH BÁO KẸT ─────────────────────────────────────
# 07/12 người dùng thấy tin Telegram trễ 2-3 kỳ so với Vietlott nhưng tin không nói
# trễ bao lâu hay vì sao. Lịch quay cố định cho biết giờ quay của kỳ -> so với giờ
# gửi tin là ra độ trễ; nguồn phụ và "không có kỳ mới" được nói ra thay vì chỉ ghi log.
GIO_MO_VN = GIO_KY_DAU_VN          # 06:06 — kỳ đầu ngày
GIO_DONG_VN = 22                   # sau 22:00 VN không còn kỳ nào (kỳ cuối 21:54)
TRE_BINH_THUONG_PHUT = 2           # watcher hỏi mỗi 10 giây: trễ 0-2 phút là bình thường


def tre_tin(dn: int, bay_gio_utc):
    """(giờ quay theo lịch dạng 'HH:MM' giờ VN, số phút trễ) của kỳ dn tại bay_gio_utc
    (datetime UTC naive). None nếu lịch không áp dụng được (kỳ cũ hơn neo, hoặc giờ
    quay lệch xa bay_gio_utc quá 1 ngày / nằm ở tương lai — neo hỏng, đừng nói bậy)."""
    if dn is None or dn < KY_HIEU_LUC:
        return None
    try:
        bay_gio_vn = bay_gio_utc.replace(tzinfo=None) + LECH_VN
        giay = giay_toi_gio_quay(dn, bay_gio_vn)
        gio_quay = bay_gio_vn + timedelta(seconds=giay)
    except Exception:
        return None
    tre = -giay / 60.0
    if tre < -TRE_BINH_THUONG_PHUT or tre > 24 * 60:
        return None
    return gio_quay.strftime('%H:%M'), max(0, int(round(tre)))


def phut_khong_co_ky(bay_gio_utc, co_ky_luc_utc) -> int:
    """Số phút ĐANG trong giờ quay (06:06-22:00 VN) mà chưa có kỳ mới kể từ co_ky_luc_utc.
    Ngoài giờ quay = 0 (game nghỉ, không có gì để chờ). Mốc bắt đầu đếm không sớm hơn
    06:06 hôm nay, để sáng sớm không bị tính cả đêm."""
    bay_gio_utc = bay_gio_utc.replace(tzinfo=None)
    vn = bay_gio_utc + LECH_VN
    mo = vn.replace(hour=GIO_MO_VN[0], minute=GIO_MO_VN[1], second=0, microsecond=0)
    if vn < mo or vn.hour >= GIO_DONG_VN:
        return 0
    moc = max(co_ky_luc_utc.replace(tzinfo=None), mo - LECH_VN)
    return max(0, int((bay_gio_utc - moc).total_seconds() // 60))


# ── P308: KỲ LẼ RA ĐÃ CÓ THEO LỊCH ──────────────────────────────────────────
# 08/12 DB đứng ở #199961 (14:54) từ 14:54 tới ít nhất 15:36 (7 kỳ) mà watcher chỉ ghi
# "Không có kỳ mới": trang chủ Vietlott vẫn trả 200 nên nguồn phụ không được gọi. Lịch quay
# cố định cho biết kỳ nào lẽ ra đã có; DB thiếu kỳ đó quá `tre_phut` thì coi là "Vietlott
# sống nhưng cũ" và hỏi nguồn phụ.
TRE_NGUON_CU_PHUT = 8          # kỳ quay xong quá ngần này phút mà chưa thấy -> nguồn cũ


def trong_gio_quay(bay_gio_utc) -> bool:
    """06:06 <= giờ VN < 22:00 (kỳ cuối 21:54)."""
    vn = bay_gio_utc.replace(tzinfo=None) + LECH_VN
    mo = vn.replace(hour=GIO_KY_DAU_VN[0], minute=GIO_KY_DAU_VN[1], second=0, microsecond=0)
    return mo <= vn and vn.hour < 22


def ky_nen_co(bay_gio_utc, tre_phut: int = TRE_NGUON_CU_PHUT):
    """Số kỳ MỚI NHẤT lẽ ra đã quay xong từ `tre_phut` phút trước theo lịch cố định.
    None nếu ngoài giờ quay hoặc kỳ tính ra nằm trước neo lịch (KY_HIEU_LUC)."""
    bay_gio_utc = bay_gio_utc.replace(tzinfo=None)
    if not trong_gio_quay(bay_gio_utc):
        return None
    vn = bay_gio_utc + LECH_VN - timedelta(minutes=tre_phut)
    dn = ky_sap_quay(vn) - 1
    return dn if dn >= KY_HIEU_LUC else None


def so_ky_tre(bay_gio_utc, cuoi, tre_phut: int = TRE_NGUON_CU_PHUT) -> int:
    """Số kỳ DB đang thiếu so với lịch (0 nếu không biết / ngoài giờ)."""
    nen = ky_nen_co(bay_gio_utc, tre_phut)
    if nen is None or not cuoi:
        return 0
    return max(0, nen - int(cuoi))

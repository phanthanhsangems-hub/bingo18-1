"""P308: theo dõi MẤT MẠNG cho watcher (sync_to_supabase.py --mode watch).

Vì sao có file này: 18/12 21:00-22:08 và 19/12 16:37-17:40 mạng từ máy nhà ra ngoài đứt
(DNS "Name or service not known", timeout Supabase/Telegram/Cloud Run/Vietlott) trong khi
máy vẫn bật. Watcher cứ thử lại mỗi 10-55 giây và không ai biết:
  * watchdog cũ (P279) chỉ bắt vòng lặp ĐỨNG quá 20 phút; vòng lặp quay mà lỗi liên tục
    vẫn được coi là "đang chạy";
  * khi mạng về, watcher chỉ bù kỳ ở lần fill_gaps kế tiếp (tới 10 phút sau);
  * `--mode gaps` gọi get_conn() đúng một lần nên gặp lỗi bắt tay tạm thời là chết.

Không import sync_to_supabase (tránh vòng tròn) và không đụng DB/mạng khi import, để test
được bằng đồng hồ giả.
"""
import socket
import time

NGUONG_MAT_MANG = 120     # giây KHÔNG nối được DB liên tục thì mới tính là "mất mạng"
NGUONG_CANH_GAC = 600     # giây không có vòng nào lấy được DB thành công -> canh gác ra tay
NGUONG_BAO_TIN = 300      # mất mạng từ ngần này giây thì khi về mới báo Telegram

# Lỗi xác thực / bị chặn: KHÔNG thử lại dồn dập (kéo dài lệnh chặn của Supabase). Giữ khớp
# với danh sách đã dùng trong mode_watch từ P279.
KHOA_XAC_THUC = ('authentication', 'ECIRCUITBREAKER', 'password', 'ESSLREQUIRED', 'Tenant or user')


def loi_xac_thuc(e) -> bool:
    s = str(e)
    return any(k in s for k in KHOA_XAC_THUC)


def loi_tam_thoi(e) -> bool:
    """Mọi lỗi nối DB trừ xác thực: DNS, timeout, bắt tay Supavisor
    ("server didn't return client encoding"), hết slot, rớt kết nối giữa chừng."""
    return not loi_xac_thuc(e)


def mang_thong(host: str, port: int, cho: float = 5.0) -> bool:
    """DNS + TCP tới máy chủ DB có thông không (không cần đăng nhập)."""
    if not host:
        return False
    try:
        s = socket.create_connection((host, int(port)), timeout=cho)
        try:
            s.close()
        except Exception:
            pass
        return True
    except Exception:
        return False


class TheoDoiMang:
    """Ghi nhận vòng lặp watcher lấy được DB hay không.

    - ghi_thanh_cong(): vòng vừa truy vấn DB được. Trả số giây đã mất mạng nếu vừa hết một
      đợt mất >= nguong_mat (để bù kỳ ngay), ngược lại 0.
    - ghi_loi(): vòng vừa lỗi nối DB. Trả True đúng 1 lần, lúc bước vào trạng thái mất mạng.
    - hanh_dong_canh_gac(): cho luồng canh gác: 'khong' | 'cho_mang' | 'khoi_dong_lai'.
    """

    def __init__(self, dong_ho=time.time, nguong_mat=NGUONG_MAT_MANG,
                 nguong_canh_gac=NGUONG_CANH_GAC):
        self._now = dong_ho
        self.nguong_mat = nguong_mat
        self.nguong_canh_gac = nguong_canh_gac
        self.ok_luc = dong_ho()       # lần cuối truy vấn DB thành công
        self.mat_tu = None            # None = đang bình thường
        self.hoan_den = 0.0           # đang chờ có chủ đích (lùi dần sai mật khẩu) tới lúc này

    def mat_mang(self) -> bool:
        return self.mat_tu is not None

    def giay_mat(self) -> float:
        """Đã bao lâu kể từ lần truy vấn DB thành công cuối cùng."""
        return self._now() - self.ok_luc

    def ghi_thanh_cong(self) -> int:
        n = self._now()
        da_mat = int(n - self.mat_tu) if self.mat_tu is not None else 0
        self.mat_tu = None
        self.ok_luc = n
        self.hoan_den = 0.0
        return da_mat

    def ghi_loi(self) -> bool:
        if self.mat_tu is None and self._now() - self.ok_luc >= self.nguong_mat:
            self.mat_tu = self.ok_luc
            return True
        return False

    def hoan(self, giay: float) -> None:
        """Chờ có chủ đích `giay` giây (không phải treo) -> canh gác bỏ qua."""
        self.hoan_den = self._now() + giay

    def hanh_dong_canh_gac(self, mang_thong_fn) -> str:
        n = self._now()
        if n < self.hoan_den or n - self.ok_luc < self.nguong_canh_gac:
            return 'khong'
        # Mạng thật sự đứt thì khởi động lại tiến trình chỉ gây ồn (18/12 21:24 vừa khởi động
        # lại vẫn "Name or service not known"): chờ. Mạng thông mà vẫn không lấy được DB
        # tức là tiến trình kẹt trạng thái xấu (socket chết...) -> khởi động lại.
        return 'khoi_dong_lai' if mang_thong_fn() else 'cho_mang'


def thu_ket_noi_lai(ket_noi, lan_thu: int = 5, cho_dau: float = 2.0, ngu=time.sleep):
    """Gọi ket_noi() tối đa lan_thu lần với lùi dần 2,4,8,16s.

    Chỉ thử lại psycopg2.OperationalError KHÔNG phải xác thực (lỗi tạm thời: DNS, timeout,
    bắt tay Supavisor). Lỗi khác và lỗi xác thực ném ngay; lần cuối thất bại ném lỗi gốc.
    """
    import psycopg2
    cho = cho_dau
    for lan in range(lan_thu):
        try:
            return ket_noi()
        except psycopg2.OperationalError as e:
            if not loi_tam_thoi(e) or lan == lan_thu - 1:
                raise
            ngu(cho)
            cho *= 2

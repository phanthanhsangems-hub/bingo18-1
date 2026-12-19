# Mạng dự phòng và cảnh báo ngoài máy cho watcher (P308)

Bối cảnh: 18/12 21:00–22:08 và 19/12 16:37–17:40 mạng nhà ra ngoài đứt (DNS / timeout) trong khi
máy vẫn bật; đếm `sync.log` cho thấy mỗi tuần mất 1–21 giờ trong giờ chơi (06–22h). Lúc mất
mạng, chính máy nhà không gửi được Telegram, nên **cảnh báo phải đến từ bên ngoài máy**.

Phần mã trong repo (P308) chỉ làm được: ghi rõ "MAT MANG", không khởi động lại vô ích, bù kỳ ngay
khi mạng về, thử lại `--mode gaps`, và gửi "nhịp tim" ra ngoài. Hai việc dưới đây phải làm trên máy
và tài khoản của bạn.

## 1. Cảnh báo từ bên ngoài máy (Healthchecks.io, gói miễn phí)

Tôi chưa kiểm chứng giới hạn gói miễn phí hiện tại, hãy xem trang giá của dịch vụ trước khi đăng ký.

1. Vào https://healthchecks.io, tạo tài khoản, bấm **Add Check**.
2. Đặt tên `bingo18-watcher`, **Period = 5 minutes**, **Grace Time = 10 minutes**
   (không có nhịp trong 15 phút thì báo).
3. Mục **Integrations**: thêm Telegram (làm theo hướng dẫn của trang) hoặc email.
4. Sao chép **ping URL** của check (dạng `https://hc-ping.com/<mã>`). Mã này là bí mật như mật khẩu,
   không dán vào chỗ công khai.
5. Mở file `.env` trong `C:\Users\ACER\bingo18-moi`, thêm một dòng:
   `HEARTBEAT_URL=https://hc-ping.com/<mã>`
6. Khởi động lại watcher: `scripts\tat_he_thong.bat watcher` rồi `scripts\bat_he_thong.bat`.
7. Kiểm tra: sau 1–2 phút check chuyển xanh. Thử rút dây mạng / tắt Wi-Fi 15 phút để xem tin báo.

Watcher chỉ gửi nhịp khi vòng lặp vừa truy vấn DB được và Vietlott không đang lỗi mạng liên tiếp.
Nếu xoá dòng `HEARTBEAT_URL` thì tính năng tắt, không gửi gì ra ngoài.

## 2. Đường mạng dự phòng bằng điện thoại (USB tethering)

**Giới hạn cần biết trước:** nếu modem/Wi-Fi vẫn *nối* nhưng nhà mạng hỏng (kiểu hay gặp), Windows
vẫn thấy mạng chính "đang nối" và KHÔNG tự chuyển sang điện thoại. Chỉ khi card mạng chính mất
liên kết thì Windows mới chuyển. Vì vậy các bước dưới cho bạn đường dự phòng chạy được, nhưng muốn
tự chuyển khi nhà mạng hỏng thì cần thêm một script đo mạng và đổi ưu tiên; tôi chưa viết vì không
thử được trên máy bạn. Nói nếu bạn muốn làm.

1. Điện thoại Android: cắm USB vào máy tính, vào *Cài đặt > Kết nối > Chia sẻ kết nối > Chia sẻ qua USB*
   (iPhone: bật *Điểm truy cập cá nhân*, cắm USB, cần cài Apple Devices).
2. Windows hiện thêm một card mạng mới (thường tên "Ethernet 2"). Xem tên:
   `Get-NetAdapter` (PowerShell).
3. Cho mạng chính ưu tiên cao hơn điện thoại (mở PowerShell bằng *Run as administrator*; thay tên
   card đúng với máy bạn):
   `Set-NetIPInterface -InterfaceAlias "Ethernet 2" -AutomaticMetric Disabled -InterfaceMetric 500`
4. Kiểm tra bằng `Get-NetIPInterface | Sort InterfaceMetric | ft InterfaceAlias,InterfaceMetric`:
   card điện thoại phải có số lớn nhất.
5. Dữ liệu dùng: watcher mỗi ngày chỉ cỡ vài chục MB; nên tắt cập nhật tự động trên card này
   (*Settings > Network > Properties > Metered connection = On*).
6. Thử: tắt Wi-Fi (không phải rút modem) và xem watcher có tiếp tục lấy kỳ không
   (`Get-Content sync.log -Tail 20`).

## 3. Cách đọc log sau khi vá

- `MAT KET NOI DB tu hh:mm:ss ...` = bắt đầu mất kết nối DB kéo dài từ 2 phút.
- `MAT MANG N phut ... KHONG khoi dong lai` = 10 phút không tới được máy chủ DB (mạng đứt thật).
- `WATCHDOG: N phut khong truy van duoc DB du mang van thong` = tiến trình kẹt, sẽ tự thoát để
  `start_watcher.bat` chạy lại (chỉ khi chạy qua `start_watcher.bat`).
- `MANG DA VE sau N phut ...` = vừa hết mất mạng; watcher bù kỳ ngay (tới 40 kỳ hỏi Vietlott).
  Mất từ 5 phút trở lên sẽ có tin Telegram "Mạng nhà đã về".

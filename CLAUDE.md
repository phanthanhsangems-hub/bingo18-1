# Bingo18 Predictor

Hệ thống ML dự đoán kết quả xổ số Bingo18 với real-time learning.

## Platform

- **Windows 11**, thư mục `C:\Users\ACER\bingo18-moi`. Lệnh `python` là **3.14** (watcher chạy bằng nó);
  app chạy bằng **3.11** (`py -3.11`, chọn trong `scripts\chon_python.bat`) vì thư viện ghim trong
  requirements.txt (scikit-learn 1.6.1, numpy 1.26.4...) không có bản dựng sẵn cho 3.14.
- CMD thường KHÔNG tạo được `schtasks /SC ONLOGON` (Access is denied) — cần Run as administrator;
  `cai_dat_may.bat` tự chuyển sang thư mục Startup.
- **Bật / tắt / xem hệ thống trên máy nhà** (CMD hoặc PowerShell, trong thư mục bingo18):
  `scripts\bat_he_thong.bat` · `scripts\tat_he_thong.bat [app|watcher]` · `scripts\trang_thai.bat`.
  Tắt theo dòng lệnh (cửa sổ vòng lặp .bat trước, rồi Python) — không bao giờ `taskkill /IM python.exe`.
- **Giám sát watcher (P308):** `scripts\giam_sat_watcher.bat` (tác vụ `Bingo18GiamSat`, 5 phút/lần, cài bởi
  `cai_dat_may.bat`) đọc `watcher_nhip.json` — watcher chết/treo/30 phút không có kỳ trong giờ quay thì tắt đúng PID,
  bật lại `start_watcher.bat`, báo Telegram. `scripts\tat_he_thong.bat` tạo `watcher_tat.flag` (giám sát không bật lại).
  Vòng dò kỳ chỉ nhận kỳ LIÊN TIẾP (`chon_ky_lien_tiep`); Vietlott trả trang cũ → nguồn phụ theo lịch (`gio_ky.ky_nen_co`).
- Người dùng hay gõ trong **PowerShell** (dấu nhắc `PS`): `start "x" file.bat` và `powershell -c "...$_..."`
  KHÔNG chạy ở đó — đưa lệnh dạng file .bat hoặc lệnh PowerShell thuần.
- Terminal: CMD or PowerShell (NOT bash/Linux syntax)
- **Avoid `&` for background processes** — use `start /b python app.py` instead
- **Avoid `taskkill /F /IM python.exe`** — kills sync_to_supabase.py watcher too.
  Find specific PID first: `netstat -ano | findstr :8080`, then `taskkill /F /PID <PID>`

## Architecture

- Database: Supabase PostgreSQL (~64k draws, 30k+ predictions)
- Backend: Flask Python 3.11 on Google Cloud Run (region asia-southeast1)
- **P298 (20/11/2026): app chạy TRÊN MÁY NHÀ để hết tiền Google Cloud.**
  `scripts\chay_app_may.bat` → `chay_may.py`: waitress :8080 + bộ hẹn giờ thay Cloud
  Scheduler (`/api/predict` phút chia 6 dư 3, 06:03–21:57 VN; `/api/daily-summary?bu=1`
  23:55 VN). **Bắt buộc TZ=UTC0** — mã lưu `datetime.now()` như giờ UTC; Windows để giờ VN
  là lệch 7 tiếng (chay_may.py tự kiểm, lệch thì dừng). Cài lần đầu: `scripts\cai_dat_may.bat`.
  Watcher gọi dự đoán ở app trong máy trước (`APP_MAY_URL`, mặc định http://127.0.0.1:8080),
  app trong máy chết thì gọi `CLOUD_RUN_URL`.
- Cloud Run giữ làm DỰ PHÒNG (không ai gọi = 0đ): GitHub Actions (sync-draws, gửi bù báo cáo,
  sửa giờ kỳ, kiểm tra hằng ngày, morning-digest) vẫn gọi nó; xem dashboard khi ra ngoài.
  Cloud Scheduler jobs (predict 6 phút, fetch-latest, sync-github, daily-summary...) đã TẠM DỪNG
  — đừng bật lại khi app trên máy đang chạy (chỉ tốn tiền; khoá advisory chặn được dự đoán trùng).
- Login gate: `_require_login` in `app.py` runs on **every** request when `APP_USER` is set.
  Machine callers get through only via `X-Trigger-Secret`/`X-Admin-Key` (`_machine_caller`)
  or by being listed in `_PUBLIC_PATHS`/`_CRON_PATHS`. **Adding a new cron endpoint means
  adding it to `_CRON_PATHS` or sending the secret** — otherwise it 401s silently and
  Cloud Scheduler reports nothing.
- Real-time sync: Local script `sync_to_supabase.py --mode watch` (Vietlott blocks Cloud Run IPs, so must run on user PC)
- Notifications: Telegram bot
- Dashboard: `templates/dashboard.html` served at `/`

## Key files

- `app.py` - Flask app, 15+ API endpoints. **MUST import `pandas as pd` at top**
- `prediction_service.py` - Prediction orchestration + online learning
- `models.py` - Markov, ColdNumber, MLEnsemble, Hybrid, ModelSelector
- `lstm_model.py` - LSTM models (`BingoPredictor` binary + `FullLSTMPredictor` 56-class); trained locally only — TF disabled on Cloud Run (not in requirements.txt). Confirmed no predictive signal: val_loss ≈ 4.026 (random chance), mode collapse to single combo. Keep FWBR.
- `train_lstm_full.py` - FullLSTM 56-class retrainer + FWBR backtest (local only, ~64k draws)
- `ai_predictor.py` - OpenRouter/Groq/Gemini LLM integration
- `database.py` - PostgreSQL + SQLite abstraction
- `sync_to_supabase.py` - Local watcher (reads DB_HOST/DB_USER/DB_PASSWORD from .env)
- `sync_predictions.py` - Backfill predictions for missing draws
- `admin_interface.py` - Admin endpoints

## Testing locally on Windows

```
REM Kill stale server first:
netstat -ano | findstr :8080
taskkill /F /PID <PID>

REM Run in foreground:
python app.py

REM In another CMD:
curl http://localhost:8080/api/health
```

## Deployment

Two-step (avoids ContainerImageImportFailed with --source):
```
gcloud builds submit --tag asia-southeast1-docker.pkg.dev/bingo18-predictor/bingo18-images/bingo18:TAG --project bingo18-predictor
gcloud run deploy bingo18 --image asia-southeast1-docker.pkg.dev/bingo18-predictor/bingo18-images/bingo18:TAG --region asia-southeast1 --project bingo18-predictor
```

Service URL: https://bingo18-633959711537.asia-southeast1.run.app

## Conventions

- Timestamps stored as UTC TIMESTAMP (not timestamptz)
- For VN date queries: `AT TIME ZONE 'UTC' AT TIME ZONE 'Asia/Ho_Chi_Minh'`
- Bingo18 numbers are 1-6, 3 numbers per draw, CAN repeat
- Size categories: NHO (sum 3-9), HOA (10-11), LON (12-18)
- Win definition: predicted SIZE == actual SIZE = WIN (baseline ~35%)
- match_count = số số trùng (thông tin phụ, không dùng tính thắng/thua)

## Env vars

Cloud Run set via `gcloud run services update --update-env-vars`:
- DATABASE_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
- ADMIN_SECRET_KEY, TRIGGER_SECRET
- OPENROUTER_API_KEY, GROQ_API_KEY, GEMINI_API_KEY

Local: `.env` file (load with python-dotenv — NOT auto-loaded).

## Don't

- Never commit `.env`, `data/*.db`, `*.log`
- Never hardcode credentials in code
- Never truncate `predictions` without handling `prediction_results` FK
- Never run `taskkill /F /IM python.exe` — kills the watcher too

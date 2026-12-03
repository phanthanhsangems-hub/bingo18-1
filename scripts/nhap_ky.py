"""P307: nhap ky BANG TAY khi may nha khong vao duoc vietlott.vn (IP bi chan).

Dung boi .github/workflows/nhap-ky-thu-cong.yml: nguoi dung copy ket qua tu dien thoai
(4G) roi dan vao o 'ky'. Moi dong can co: so ky (6-7 chu so) roi 3 so tu 1-6, vd
    199135 1 4 4        199135-144        #0199135  1,4,4  tong 9  Nho
Dong khong doc duoc bi LIET KE ra (khong im lang bo qua). Gio ky = ky cuoi trong DB +
6 phut x so ky lech; job 'Sua gio ky bu' moi gio se keo ve dung lich quay.

  python scripts/nhap_ky.py            # doc env KY, BASE, TRIGGER_SECRET, GHI (true/false)
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timedelta, timezone

MAX_KY = 300
_DONG = re.compile(r'(?<!\d)(\d{6,7})(?!\d)\D+?([1-6])\D*?([1-6])\D*?([1-6])(?!\d)')


def doc_ky(text: str):
    """-> (ky, loi): ky = [(draw_id, [a,b,c])] tang dan, khong trung; loi = [dong khong doc duoc]."""
    ky, loi, thay = {}, [], {}
    for dong in text.splitlines():
        d = dong.strip()
        if not d:
            continue
        m = _DONG.search(d)
        if not m:
            loi.append(d)
            continue
        dn = int(m.group(1))
        so = [int(m.group(i)) for i in (2, 3, 4)]
        if dn in ky and ky[dn] != so:
            loi.append(f"{d}   <- trung ky #{dn} nhung SO KHAC ({ky[dn]} vs {so})")
            continue
        ky[dn] = so
    return sorted(ky.items()), loi


def gan_gio(ky, moc_so: int, moc_gio: datetime):
    """Chi giu ky MOI hon moc_so; gio = moc_gio + (ky - moc_so) x 6 phut (UTC, khong tzinfo)."""
    ra = []
    for dn, so in ky:
        if dn <= moc_so:
            continue
        t = moc_gio + timedelta(minutes=6 * (dn - moc_so))
        ra.append({'draw_id': dn, 'numbers': so, 'draw_date': t.strftime('%Y-%m-%d %H:%M:%S')})
    return ra


def _json(url, **kw):
    req = urllib.request.Request(url, **kw)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    base = os.environ['BASE'].rstrip('/')
    ghi = os.environ.get('GHI', 'false').strip().lower() == 'true'
    ky, loi = doc_ky(os.environ.get('KY', ''))
    print(f"Doc duoc {len(ky)} ky, {len(loi)} dong KHONG doc duoc")
    for d in loi:
        print("  ? ", d)
    if not ky:
        sys.exit("Khong co ky nao hop le — kiem tra lai noi dung dan vao.")
    if len(ky) > MAX_KY:
        sys.exit(f"Qua {MAX_KY} ky — chia nho ra.")

    sync = _json(base + '/api/health')['components']['sync']
    moc_so = int(sync['last_draw_number'])
    moc_gio = datetime.fromisoformat(sync['last_draw_time']).astimezone(timezone.utc).replace(tzinfo=None)
    print(f"Ky cuoi trong DB: #{moc_so} luc {moc_gio:%H:%M} UTC")
    moi = gan_gio(ky, moc_so, moc_gio)
    bo = len(ky) - len(moi)
    if bo:
        print(f"Bo {bo} ky da co trong DB (<= #{moc_so})")
    if not moi:
        print("Khong co ky moi de ghi.")
        return
    thieu = sorted(set(range(moc_so + 1, moi[-1]['draw_id'] + 1)) - {m['draw_id'] for m in moi})
    for m in moi:
        t = sum(m['numbers'])
        cat = 'NHO' if t <= 9 else ('HOA' if t <= 11 else 'LON')
        print(f"  #{m['draw_id']} {m['numbers']} tong={t} {cat}  gio={m['draw_date']} UTC")
    if thieu:
        print(f"CANH BAO: thieu {len(thieu)} ky o giua: {thieu[:30]}")
    if not ghi:
        print("\nCHAY THU (ghi=false): chua ghi gi. Dung thi chay lai voi ghi=true.")
        return
    r = _json(base + '/api/ingest-draws', data=json.dumps({'draws': moi}).encode(),
              headers={'X-Trigger-Secret': os.environ['TRIGGER_SECRET'], 'Content-Type': 'application/json'})
    print("\nKET QUA GHI:", r)
    if r.get('inserted', 0) < len(moi):
        sys.exit(f"Chi ghi duoc {r.get('inserted')}/{len(moi)} ky")


if __name__ == '__main__':
    main()

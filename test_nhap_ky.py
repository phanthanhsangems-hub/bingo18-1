"""P307: doc ky dan tay + gan gio."""
import os, sys
from datetime import datetime
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scripts'))
import nhap_ky as N
DAT = HONG = 0
def kiem(t, ok, ct=''):
    global DAT, HONG
    if ok: DAT += 1
    else: HONG += 1
    print(f"  {'DAT ' if ok else 'HONG'} {t}" + ('' if ok else f" -> {ct}"))
txt = """199135 1 4 4
199136-2-2-2
#0199137  6,5,3  tong 14  Lon
0199138 144 9 Nho
199137 6 5 3
hom nay ky moi
199140 7 1 2
199139 1 2"""
ky, loi = N.doc_ky(txt)
kiem("doc 4 ky, tang dan, khong trung", ky == [(199135, [1, 4, 4]), (199136, [2, 2, 2]), (199137, [6, 5, 3]), (199138, [1, 4, 4])], ky)
kiem("liet ke 3 dong khong doc duoc", len(loi) == 3 and any('hom nay' in x for x in loi), loi)
ky2, loi2 = N.doc_ky("199135 1 4 4\n199135 1 4 5")
kiem("trung ky nhung so khac -> bao loi, giu ban dau", ky2 == [(199135, [1, 4, 4])] and len(loi2) == 1, (ky2, loi2))
kiem("so 7 khong duoc nhan", N.doc_ky("199135 7 1 2")[0] == [])
kiem("tong ghi sau 3 so khong bi coi la so", N.doc_ky("199135 1 4 4 9")[0] == [(199135, [1, 4, 4])])
moc = datetime(2026, 12, 3, 4, 42, 50)
r = N.gan_gio(ky, 199136, moc)
kiem("bo ky <= ky cuoi trong DB", [x['draw_id'] for x in r] == [199137, 199138], r)
kiem("gio = moc + 6 phut x chenh", r[0]['draw_date'] == '2026-12-03 04:48:50' and r[1]['draw_date'] == '2026-12-03 04:54:50', r)
kiem("dinh dang gui len ingest-draws", set(r[0]) == {'draw_id', 'numbers', 'draw_date'})
print(f"\nDAT: {DAT}   HONG: {HONG}")
sys.exit(1 if HONG else 0)

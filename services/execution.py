"""M3 Theo dõi WIP, truy xuất và M4 Thu thập dữ liệu công đoạn."""
import pandas as pd

from db.database import fetch_one, query_df, transaction
from services import planning as P
from services.common import now_str


def stations_in_order(ma_san_pham):
    return list(query_df("SELECT ma_tram FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu",
                         (ma_san_pham,))["ma_tram"])


def next_station(ma_lsx):
    """Trạm kế tiếp lệnh phải đi qua (None nếu đã qua hết)."""
    lsx = fetch_one("SELECT ma_san_pham FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    done = set(query_df("SELECT ma_tram FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NOT NULL",
                        (ma_lsx,))["ma_tram"])
    for s in stations_in_order(lsx["ma_san_pham"]):
        if s not in done:
            return s
    return None


def input_quantity(ma_lsx, ma_tram):
    """Số lượng vào trạm = số đạt của trạm trước; trạm đầu = số lượng kế hoạch."""
    lsx = fetch_one("SELECT ma_san_pham, so_luong_ke_hoach FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    route = stations_in_order(lsx["ma_san_pham"])
    i = route.index(ma_tram)
    if i == 0:
        return lsx["so_luong_ke_hoach"]
    prev = fetch_one("SELECT so_luong_dat FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND ma_tram = ?"
                     " AND thoi_diem_ket_thuc IS NOT NULL", (ma_lsx, route[i - 1]))
    return prev["so_luong_dat"] if prev else 0


def issue_material(ma_lsx, ts, conn):
    """Xuất vật tư theo BOM, lấy lô nhập trước xuất trước (FIFO). Trả về mã lô nguyên liệu chính."""
    req = P.material_requirements(ma_lsx)
    if req.empty:
        return None
    if not req["du"].all():
        thieu = ", ".join(req.loc[~req["du"], "ma_vat_tu"].tolist())
        raise ValueError(f"Không đủ tồn kho vật tư để xuất kho ({thieu})")

    first_lot = None
    for _, row in req.iterrows():
        ma_vt = row["ma_vat_tu"]
        can_xuat = float(row["can"])
        lots = conn.execute(
            """SELECT ma_lo, so_luong_con FROM lo_vat_tu
               WHERE ma_vat_tu = ? AND so_luong_con > 0
               ORDER BY ngay_nhap ASC, ma_lo ASC""",
            (ma_vt,),
        ).fetchall()

        for lot in lots:
            if can_xuat <= 1e-6:
                break
            ma_lo = lot[0]
            con = float(lot[1])
            lay = min(con, can_xuat)
            conn.execute("UPDATE lo_vat_tu SET so_luong_con = ? WHERE ma_lo = ?", (con - lay, ma_lo))
            conn.execute(
                """INSERT INTO giao_dich_kho (ma_lo, loai, so_luong, ma_lsx, thoi_diem)
                   VALUES (?, 'xuất', ?, ?, ?)""",
                (ma_lo, lay, ma_lsx, ts),
            )
            if first_lot is None:
                first_lot = ma_lo
            can_xuat -= lay

        if can_xuat > 1e-6:
            raise ValueError(f"Thiếu tồn kho thực tế cho vật tư {ma_vt}")

    return first_lot


def start_operation(ma_lsx, ma_tram, ts=None, ma_nv=None):
    """Công nhân báo bắt đầu công đoạn. Kiểm tra trạng thái lệnh và thứ tự trạm."""
    ts = ts or now_str()
    lsx = fetch_one(
        "SELECT ma_san_pham, trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?",
        (ma_lsx,),
    )
    if not lsx:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")
    if lsx["trang_thai"] not in (P.DA_PHAT_LENH, P.DANG_SX):
        raise ValueError(f"Lệnh {ma_lsx} đang ở trạng thái '{lsx['trang_thai']}', chưa thể vận hành")

    expected = next_station(ma_lsx)
    if expected is None:
        raise ValueError(f"Lệnh {ma_lsx} đã hoàn thành tất cả các trạm")
    if ma_tram != expected:
        raise ValueError(f"Sai thứ tự công đoạn: trạm kế tiếp của {ma_lsx} phải là {expected}, không phải {ma_tram}")

    running = fetch_one(
        "SELECT id FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND ma_tram = ? AND thoi_diem_ket_thuc IS NULL",
        (ma_lsx, ma_tram),
    )
    if running:
        raise ValueError(f"Trạm {ma_tram} của lệnh {ma_lsx} đang chạy (log_id={running['id']})")

    if ma_nv is None:
        pc = fetch_one(
            "SELECT ma_nv FROM phan_cong WHERE ma_lsx = ? AND ma_tram = ?",
            (ma_lsx, ma_tram),
        )
        ma_nv = pc["ma_nv"] if pc else None

    route = stations_in_order(lsx["ma_san_pham"])
    is_first_station = (ma_tram == route[0])

    with transaction() as conn:
        ma_lo = None
        if is_first_station:
            ma_lo = issue_material(ma_lsx, ts, conn)
            if lsx["trang_thai"] == P.DA_PHAT_LENH:
                P.change_status(ma_lsx, P.DANG_SX, ts=ts, conn=conn)
        else:
            prev_lot = conn.execute(
                "SELECT ma_lo_vat_tu FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND ma_lo_vat_tu IS NOT NULL ORDER BY id ASC LIMIT 1",
                (ma_lsx,),
            ).fetchone()
            ma_lo = prev_lot[0] if prev_lot else None

        cur = conn.execute(
            """INSERT INTO nhat_ky_cong_doan
               (ma_lsx, ma_tram, ma_nv, ma_lo_vat_tu, thoi_diem_bat_dau)
               VALUES (?, ?, ?, ?, ?)""",
            (ma_lsx, ma_tram, ma_nv, ma_lo, ts),
        )
        return cur.lastrowid


def finish_operation(log_id, so_dat, so_loi, ts=None):
    """Báo kết thúc công đoạn; trạm cuối thì cập nhật kết quả lệnh và chuyển Hoàn thành."""
    ts = ts or now_str()
    if so_dat < 0 or so_loi < 0:
        raise ValueError("Số lượng đạt và số lượng lỗi không được âm")

    log = fetch_one(
        "SELECT id, ma_lsx, ma_tram, thoi_diem_ket_thuc FROM nhat_ky_cong_doan WHERE id = ?",
        (log_id,),
    )
    if not log:
        raise ValueError(f"Không tìm thấy nhật ký công đoạn id={log_id}")
    if log["thoi_diem_ket_thuc"] is not None:
        raise ValueError(f"Nhật ký công đoạn id={log_id} đã được kết thúc trước đó")

    ma_lsx = log["ma_lsx"]
    ma_tram = log["ma_tram"]
    qty_in = input_quantity(ma_lsx, ma_tram)
    if so_dat + so_loi > qty_in:
        raise ValueError(f"Tổng đạt ({so_dat}) + lỗi ({so_loi}) vượt quá số lượng đầu vào ({qty_in})")

    lsx = fetch_one("SELECT ma_san_pham FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    route = stations_in_order(lsx["ma_san_pham"])
    is_last_station = (ma_tram == route[-1])

    with transaction() as conn:
        conn.execute(
            """UPDATE nhat_ky_cong_doan
               SET thoi_diem_ket_thuc = ?, so_luong_dat = ?, so_luong_loi = ?
               WHERE id = ?""",
            (ts, int(so_dat), int(so_loi), log_id),
        )
        if is_last_station:
            tot_loi = conn.execute(
                "SELECT COALESCE(SUM(so_luong_loi), 0) FROM nhat_ky_cong_doan WHERE ma_lsx = ?",
                (ma_lsx,),
            ).fetchone()[0]
            conn.execute(
                "UPDATE lenh_san_xuat SET so_luong_dat = ?, so_luong_loi = ? WHERE ma_lsx = ?",
                (int(so_dat), int(tot_loi), ma_lsx),
            )
            P.change_status(ma_lsx, P.HOAN_THANH, ts=ts, conn=conn)


def wip_status():
    """Bảng WIP: lệnh đang sản xuất, trạm hiện tại, số trạm đã qua."""
    df_lsx = query_df(
        """SELECT l.ma_lsx, l.ma_dh, l.ma_san_pham, s.ten_san_pham,
                  l.so_luong_ke_hoach, l.trang_thai, l.bat_dau_kh, l.ket_thuc_kh
           FROM lenh_san_xuat l
           JOIN san_pham s ON s.ma_san_pham = l.ma_san_pham
           WHERE l.trang_thai IN (?, ?)
           ORDER BY l.uu_tien ASC, l.ma_lsx ASC""",
        (P.DA_PHAT_LENH, P.DANG_SX),
    )
    cols = ["ma_lsx", "ma_dh", "ma_san_pham", "ten_san_pham", "so_luong_ke_hoach",
            "trang_thai", "so_tram_da_qua", "tong_so_tram", "tram_hien_tai", "trang_thai_tram"]
    if df_lsx.empty:
        return pd.DataFrame(columns=cols)

    rows = []
    for _, r in df_lsx.iterrows():
        ma_lsx = r["ma_lsx"]
        route = stations_in_order(r["ma_san_pham"])
        done_df = query_df(
            "SELECT ma_tram FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NOT NULL",
            (ma_lsx,),
        )
        done_cnt = len(done_df)
        nxt = next_station(ma_lsx)
        running = fetch_one(
            "SELECT ma_tram FROM nhat_ky_cong_doan WHERE ma_lsx = ? AND thoi_diem_ket_thuc IS NULL",
            (ma_lsx,),
        )
        if running:
            cur_tram = running["ma_tram"]
            st_tram = "Đang gia công"
        elif nxt:
            cur_tram = nxt
            st_tram = "Chờ bắt đầu"
        else:
            cur_tram = "Hoàn tất"
            st_tram = "Đã xong"

        rows.append({
            "ma_lsx": ma_lsx,
            "ma_dh": r["ma_dh"],
            "ma_san_pham": r["ma_san_pham"],
            "ten_san_pham": r["ten_san_pham"],
            "so_luong_ke_hoach": r["so_luong_ke_hoach"],
            "trang_thai": r["trang_thai"],
            "so_tram_da_qua": done_cnt,
            "tong_so_tram": len(route),
            "tram_hien_tai": cur_tram,
            "trang_thai_tram": st_tram,
        })
    return pd.DataFrame(rows)


def trace_order(ma_lsx):
    """Hồ sơ phả hệ của một lệnh: công đoạn, lô vật tư, kiểm tra, dừng máy."""
    lenh = fetch_one(
        """SELECT l.*, d.ma_kh, k.ten_kh, s.ten_san_pham
           FROM lenh_san_xuat l
           JOIN don_hang d ON d.ma_dh = l.ma_dh
           JOIN khach_hang k ON k.ma_kh = d.ma_kh
           JOIN san_pham s ON s.ma_san_pham = l.ma_san_pham
           WHERE l.ma_lsx = ?""",
        (ma_lsx,),
    )
    cong_doan = query_df(
        """SELECT nk.id, nk.ma_tram, t.ten_tram, nk.ma_nv, n.ho_ten,
                  nk.ma_lo_vat_tu, nk.thoi_diem_bat_dau, nk.thoi_diem_ket_thuc,
                  nk.so_luong_dat, nk.so_luong_loi
           FROM nhat_ky_cong_doan nk
           JOIN tram t ON t.ma_tram = nk.ma_tram
           LEFT JOIN nhan_vien n ON n.ma_nv = nk.ma_nv
           WHERE nk.ma_lsx = ?
           ORDER BY nk.id""",
        (ma_lsx,),
    )
    vat_tu = query_df(
        """SELECT gd.id, gd.ma_lo, lo.ma_vat_tu, vt.ten_vat_tu, lo.ma_ncc,
                  ncc.ten_ncc, lo.so_chung_chi, gd.so_luong, gd.thoi_diem
           FROM giao_dich_kho gd
           JOIN lo_vat_tu lo ON lo.ma_lo = gd.ma_lo
           JOIN vat_tu vt ON vt.ma_vat_tu = lo.ma_vat_tu
           JOIN nha_cung_cap ncc ON ncc.ma_ncc = lo.ma_ncc
           WHERE gd.ma_lsx = ? AND gd.loai = 'xuất'
           ORDER BY gd.id""",
        (ma_lsx,),
    )
    kiem_tra = query_df(
        """SELECT kt.*, ml.ten_loi
           FROM kiem_tra_chat_luong kt
           LEFT JOIN ma_loi ml ON ml.ma_loi = kt.ma_loi
           WHERE kt.ma_lsx = ?
           ORDER BY kt.id""",
        (ma_lsx,),
    )
    dung_may = query_df(
        """SELECT dm.*, tb.ma_tram, nn.ten AS ten_nguyen_nhan
           FROM dung_may dm
           JOIN thiet_bi tb ON tb.ma_tb = dm.ma_tb
           JOIN nguyen_nhan_dung nn ON nn.ma_nguyen_nhan = dm.ma_nguyen_nhan
           WHERE dm.ma_lsx = ?
           ORDER BY dm.id""",
        (ma_lsx,),
    )
    return {
        "lenh": lenh,
        "cong_doan": cong_doan,
        "vat_tu": vat_tu,
        "kiem_tra": kiem_tra,
        "dung_may": dung_may,
    }


def trace_lot(ma_lo):
    """Truy xuất ngược: lô vật tư đã dùng cho những lệnh, đơn hàng, khách hàng nào."""
    return query_df(
        """SELECT DISTINCT gd.ma_lo, lo.ma_vat_tu, vt.ten_vat_tu,
                  gd.ma_lsx, l.trang_thai AS trang_thai_lsx,
                  l.ma_dh, d.ma_kh, kh.ten_kh,
                  gd.so_luong AS so_luong_xuat, gd.thoi_diem
           FROM giao_dich_kho gd
           JOIN lo_vat_tu lo ON lo.ma_lo = gd.ma_lo
           JOIN vat_tu vt ON vt.ma_vat_tu = lo.ma_vat_tu
           JOIN lenh_san_xuat l ON l.ma_lsx = gd.ma_lsx
           JOIN don_hang d ON d.ma_dh = l.ma_dh
           JOIN khach_hang kh ON kh.ma_kh = d.ma_kh
           WHERE gd.ma_lo = ? AND gd.loai = 'xuất'
           ORDER BY gd.thoi_diem""",
        (ma_lo,),
    )
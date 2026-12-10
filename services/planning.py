"""M2 Lệnh sản xuất và điều độ."""
import pandas as pd

from db.database import fetch_one, query_df, transaction
from services.common import (due_in_work_minutes, now_str, to_dt, to_str,
                             work_minutes_to_dt)

# ---------- Vòng đời trạng thái lệnh (Bước 3, mục 4.1) ----------
MOI_TAO, DA_LAP_LICH, DA_PHAT_LENH = "Mới tạo", "Đã lập lịch", "Đã phát lệnh"
DANG_SX, TAM_DUNG, HOAN_THANH, DA_DONG, DA_HUY = (
    "Đang sản xuất", "Tạm dừng", "Hoàn thành", "Đã đóng", "Đã hủy")

TRANSITIONS = {
    MOI_TAO: {DA_LAP_LICH, DA_HUY},
    DA_LAP_LICH: {DA_PHAT_LENH, DA_HUY, DA_LAP_LICH},   # được lập lịch lại
    DA_PHAT_LENH: {DANG_SX},
    DANG_SX: {TAM_DUNG, HOAN_THANH},
    TAM_DUNG: {DANG_SX},
    HOAN_THANH: {DA_DONG},
    DA_DONG: set(),
    DA_HUY: set(),
}
RULES = {"FIFO": "Đến trước làm trước (ngày đặt)",
         "EDD": "Hạn giao sớm nhất trước",
         "SPT": "Thời gian gia công ngắn nhất trước"}


def can_transition(cur, new):
    return new in TRANSITIONS.get(cur, set())


def change_status(ma_lsx, new, ts=None, conn=None):
    """Đổi trạng thái lệnh, chặn chuyển trạng thái không hợp lệ, ghi lịch sử."""
    ts = ts or now_str()

    def _run(c):
        row = c.execute("SELECT trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,)).fetchone()
        if not row:
            raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")
        cur = row[0]
        if not can_transition(cur, new):
            raise ValueError(f"Không thể chuyển trạng thái lệnh {ma_lsx} từ '{cur}' sang '{new}'")
        c.execute("UPDATE lenh_san_xuat SET trang_thai = ? WHERE ma_lsx = ?", (new, ma_lsx))
        c.execute(
            "INSERT INTO lich_su_trang_thai (ma_lsx, tu_trang_thai, den_trang_thai, thoi_diem) VALUES (?, ?, ?, ?)",
            (ma_lsx, cur, new, ts),
        )

    if conn is not None:
        _run(conn)
    else:
        with transaction() as c:
            _run(c)


def new_order_code(day, conn):
    """Sinh mã LSX-yyMMdd-xx kế tiếp cho ngày day."""
    prefix = f"LSX-{to_dt(day):%y%m%d}-"
    n = conn.execute("SELECT COUNT(*) FROM lenh_san_xuat WHERE ma_lsx LIKE ?", (prefix + "%",)).fetchone()[0]
    return f"{prefix}{n + 1:02d}"


def create_work_order(ma_dh, ts=None):
    """Tạo lệnh sản xuất từ một đơn hàng 'mới'. Trả về mã lệnh."""
    ts = ts or now_str()
    with transaction() as conn:
        dh = conn.execute(
            "SELECT ma_dh, ma_san_pham, so_luong, trang_thai FROM don_hang WHERE ma_dh = ?",
            (ma_dh,),
        ).fetchone()
        if not dh:
            raise ValueError(f"Không tìm thấy đơn hàng {ma_dh}")
        if dh[3] != "mới":
            raise ValueError(f"Đơn hàng {ma_dh} đang ở trạng thái '{dh[3]}', không thể lập lệnh")

        ma_lsx = new_order_code(ts, conn)
        conn.execute(
            """INSERT INTO lenh_san_xuat
               (ma_lsx, ma_dh, ma_san_pham, so_luong_ke_hoach, trang_thai, ngay_tao)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (ma_lsx, ma_dh, dh[1], dh[2], MOI_TAO, ts),
        )
        conn.execute("UPDATE don_hang SET trang_thai = 'đã lập lệnh' WHERE ma_dh = ?", (ma_dh,))
        conn.execute(
            "INSERT INTO lich_su_trang_thai (ma_lsx, tu_trang_thai, den_trang_thai, thoi_diem) VALUES (?, ?, ?, ?)",
            (ma_lsx, None, MOI_TAO, ts),
        )
    return ma_lsx


def get_routing(ma_san_pham):
    return query_df("SELECT * FROM quy_trinh WHERE ma_san_pham = ? ORDER BY thu_tu", (ma_san_pham,))


def material_requirements(ma_lsx):
    """Nhu cầu vật tư của lệnh = định mức x (1 + hao hụt) x số lượng; so với tồn kho."""
    lsx = fetch_one("SELECT ma_san_pham, so_luong_ke_hoach FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if not lsx:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

    sql = """
        SELECT b.ma_vat_tu, v.ten_vat_tu, b.don_vi, b.dinh_muc, b.ty_le_hao_hut_pct,
               COALESCE((SELECT SUM(so_luong_con) FROM lo_vat_tu l WHERE l.ma_vat_tu = b.ma_vat_tu), 0) AS ton_kho
        FROM bom b
        JOIN vat_tu v ON v.ma_vat_tu = b.ma_vat_tu
        WHERE b.ma_san_pham = ?
        ORDER BY b.ma_vat_tu
    """
    df = query_df(sql, (lsx["ma_san_pham"],))
    if df.empty:
        return pd.DataFrame(columns=["ma_vat_tu", "ten_vat_tu", "don_vi", "can", "ton_kho", "thieu", "du"])

    qty = lsx["so_luong_ke_hoach"]
    df["can"] = df["dinh_muc"] * (1.0 + df["ty_le_hao_hut_pct"].fillna(0) / 100.0) * qty
    df["thieu"] = (df["can"] - df["ton_kho"]).clip(lower=0.0)
    df["du"] = df["ton_kho"] >= (df["can"] - 1e-6)
    return df[["ma_vat_tu", "ten_vat_tu", "don_vi", "can", "ton_kho", "thieu", "du"]]


def schedule_orders(rule, start_day, orders=None):
    """Lập lịch flow shop 5 trạm, chuyển cả lô giữa các trạm.

    rule: FIFO | EDD | SPT. orders: DataFrame lệnh cần xếp (mặc định: lệnh Mới tạo/Đã lập lịch).
    Trả về (plan, summary): plan = mỗi lệnh x mỗi trạm có bat_dau/ket_thuc;
    summary = mỗi lệnh có thời điểm hoàn thành, hạn giao, số phút trễ.
    """
    if rule not in RULES:
        raise ValueError(f"Quy tắc điều độ không hợp lệ: {rule}")

    if orders is None:
        orders = query_df(
            """SELECT l.ma_lsx, l.ma_dh, l.ma_san_pham, l.so_luong_ke_hoach, l.trang_thai,
                      d.ngay_dat, d.ngay_giao
               FROM lenh_san_xuat l
               JOIN don_hang d ON d.ma_dh = l.ma_dh
               WHERE l.trang_thai IN (?, ?)""",
            (MOI_TAO, DA_LAP_LICH),
        )
    else:
        orders = orders.copy()

    plan_cols = ["ma_lsx", "ma_dh", "ma_san_pham", "thu_tu", "ma_tram", "ten_cong_doan",
                 "start_min", "end_min", "bat_dau", "ket_thuc", "uu_tien"]
    sum_cols = ["ma_lsx", "ma_dh", "ma_san_pham", "so_luong", "ngay_dat", "ngay_giao",
                "uu_tien", "hoan_thanh_min", "hoan_thanh", "han_giao_min", "tre_phut"]
    if orders.empty:
        return pd.DataFrame(columns=plan_cols), pd.DataFrame(columns=sum_cols)

    # Tính tổng thời gian gia công của từng lệnh để phục vụ sắp xếp SPT
    routings = {}
    total_proc = {}
    for _, row in orders.iterrows():
        rt = get_routing(row["ma_san_pham"])
        routings[row["ma_lsx"]] = rt
        qty = row["so_luong_ke_hoach"]
        tot = (rt["thoi_gian_chuan_bi_phut"].fillna(0) + rt["thoi_gian_chuan_phut"] * qty).sum()
        total_proc[row["ma_lsx"]] = tot

    orders["tong_thoi_gian"] = orders["ma_lsx"].map(total_proc)

    if rule == "FIFO":
        orders = orders.sort_values(["ngay_dat", "ma_dh", "ma_lsx"]).reset_index(drop=True)
    elif rule == "EDD":
        orders = orders.sort_values(["ngay_giao", "ngay_dat", "ma_lsx"]).reset_index(drop=True)
    elif rule == "SPT":
        orders = orders.sort_values(["tong_thoi_gian", "ngay_giao", "ma_lsx"]).reset_index(drop=True)

    station_free = {}  # thời điểm rảnh (phút làm việc) của từng trạm
    plan_rows = []
    sum_rows = []

    for idx, ord_row in orders.iterrows():
        prio = idx + 1
        ma_lsx = ord_row["ma_lsx"]
        qty = ord_row["so_luong_ke_hoach"]
        rt = routings[ma_lsx]
        prev_end = 0.0

        for _, step in rt.iterrows():
            tram = step["ma_tram"]
            dur = float(step["thoi_gian_chuan_bi_phut"] or 0.0) + float(step["thoi_gian_chuan_phut"]) * qty
            st = max(prev_end, station_free.get(tram, 0.0))
            en = st + dur
            station_free[tram] = en
            prev_end = en

            plan_rows.append({
                "ma_lsx": ma_lsx,
                "ma_dh": ord_row["ma_dh"],
                "ma_san_pham": ord_row["ma_san_pham"],
                "thu_tu": int(step["thu_tu"]),
                "ma_tram": tram,
                "ten_cong_doan": step["ten_cong_doan"],
                "start_min": st,
                "end_min": en,
                "bat_dau": to_str(work_minutes_to_dt(start_day, st)),
                "ket_thuc": to_str(work_minutes_to_dt(start_day, en)),
                "uu_tien": prio,
            })

        due_min = due_in_work_minutes(start_day, ord_row["ngay_giao"])
        late_min = max(0.0, prev_end - due_min)
        sum_rows.append({
            "ma_lsx": ma_lsx,
            "ma_dh": ord_row["ma_dh"],
            "ma_san_pham": ord_row["ma_san_pham"],
            "so_luong": int(qty),
            "ngay_dat": ord_row["ngay_dat"],
            "ngay_giao": ord_row["ngay_giao"],
            "uu_tien": prio,
            "hoan_thanh_min": prev_end,
            "hoan_thanh": to_str(work_minutes_to_dt(start_day, prev_end)),
            "han_giao_min": due_min,
            "tre_phut": late_min,
        })

    return pd.DataFrame(plan_rows), pd.DataFrame(sum_rows)


def compare_rules(start_day):
    """So sánh 3 quy tắc: makespan, tổng phút trễ, số lệnh trễ."""
    rows = []
    for r in RULES:
        _, summary = schedule_orders(r, start_day)
        if summary.empty:
            rows.append({"quy_tac": r, "mo_ta": RULES[r], "makespan_phut": 0.0,
                         "tong_tre_phut": 0.0, "so_lenh_tre": 0})
        else:
            rows.append({
                "quy_tac": r,
                "mo_ta": RULES[r],
                "makespan_phut": float(summary["hoan_thanh_min"].max()),
                "tong_tre_phut": float(summary["tre_phut"].sum()),
                "so_lenh_tre": int((summary["tre_phut"] > 0).sum()),
            })
    return pd.DataFrame(rows)


def save_schedule(plan):
    """Ghi thứ tự ưu tiên và thời gian kế hoạch vào lệnh, chuyển sang Đã lập lịch."""
    if plan is None or plan.empty:
        return
    ts = now_str()
    with transaction() as conn:
        for ma_lsx, g in plan.groupby("ma_lsx"):
            bat_dau = g["bat_dau"].min()
            ket_thuc = g["ket_thuc"].max()
            uu_tien = int(g["uu_tien"].iloc[0]) if "uu_tien" in g.columns else None
            conn.execute(
                "UPDATE lenh_san_xuat SET uu_tien = ?, bat_dau_kh = ?, ket_thuc_kh = ? WHERE ma_lsx = ?",
                (uu_tien, bat_dau, ket_thuc, ma_lsx),
            )
            change_status(ma_lsx, DA_LAP_LICH, ts=ts, conn=conn)


def eligible_workers(ma_tram, ma_ca=None):
    sql = """SELECT n.ma_nv, n.ho_ten, n.ma_ca, k.muc_thanh_thao FROM nhan_vien n
             JOIN ky_nang k ON k.ma_nv = n.ma_nv WHERE k.ma_tram = ? AND n.vai_tro = 'công nhân'"""
    params = [ma_tram]
    if ma_ca:
        sql += " AND n.ma_ca = ?"
        params.append(ma_ca)
    return query_df(sql + " ORDER BY k.muc_thanh_thao DESC, n.ma_nv", tuple(params))


def assign_worker(ma_lsx, ma_tram, ma_nv, ma_ca, ngay):
    """Phân công công nhân cho một công đoạn; chặn người không có kỹ năng ở trạm đó."""
    ngay_str = str(ngay)[:10]
    with transaction() as conn:
        nv = conn.execute(
            "SELECT vai_tro, ma_ca FROM nhan_vien WHERE ma_nv = ?", (ma_nv,)
        ).fetchone()
        if not nv:
            raise ValueError(f"Không tìm thấy nhân viên {ma_nv}")
        if nv[0] != "công nhân":
            raise ValueError(f"Nhân viên {ma_nv} có vai trò '{nv[0]}', không phải công nhân vận hành")

        kn = conn.execute(
            "SELECT muc_thanh_thao FROM ky_nang WHERE ma_nv = ? AND ma_tram = ?",
            (ma_nv, ma_tram),
        ).fetchone()
        if not kn:
            raise ValueError(f"Công nhân {ma_nv} chưa có kỹ năng tại trạm {ma_tram}")

        conn.execute(
            """INSERT INTO phan_cong (ma_lsx, ma_tram, ma_nv, ma_ca, ngay)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(ma_lsx, ma_tram) DO UPDATE SET
                   ma_nv = excluded.ma_nv,
                   ma_ca = excluded.ma_ca,
                   ngay = excluded.ngay""",
            (ma_lsx, ma_tram, ma_nv, ma_ca, ngay_str),
        )


def auto_assign(ma_lsx, ma_ca, ngay):
    """Gán cho mỗi trạm công nhân thành thạo nhất trong ca."""
    lsx = fetch_one("SELECT ma_san_pham FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if not lsx:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")
    rt = get_routing(lsx["ma_san_pham"])
    for ma_tram in rt["ma_tram"]:
        df_w = eligible_workers(ma_tram, ma_ca=ma_ca)
        if df_w.empty:
            raise ValueError(f"Không có công nhân đủ kỹ năng cho trạm {ma_tram} trong ca {ma_ca}")
        best_nv = df_w.iloc[0]["ma_nv"]
        assign_worker(ma_lsx, ma_tram, best_nv, ma_ca, ngay)


def release_order(ma_lsx, ts=None):
    """Phát lệnh xuống trạm: đủ vật tư và đủ phân công 5 trạm mới được phát."""
    ts = ts or now_str()
    lsx = fetch_one("SELECT ma_san_pham, trang_thai FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if not lsx:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")
    if not can_transition(lsx["trang_thai"], DA_PHAT_LENH):
        raise ValueError(f"Lệnh {ma_lsx} đang ở trạng thái '{lsx['trang_thai']}', cần lập lịch trước khi phát lệnh")

    req = material_requirements(ma_lsx)
    if not req.empty and not req["du"].all():
        thieu_list = ", ".join(req.loc[~req["du"], "ma_vat_tu"].tolist())
        raise ValueError(f"Không đủ tồn kho vật tư để phát lệnh ({thieu_list})")

    rt = get_routing(lsx["ma_san_pham"])
    req_stations = set(rt["ma_tram"].tolist())
    assigned_df = query_df("SELECT ma_tram FROM phan_cong WHERE ma_lsx = ?", (ma_lsx,))
    assigned_stations = set(assigned_df["ma_tram"].tolist()) if not assigned_df.empty else set()

    missing_stations = sorted(req_stations - assigned_stations)
    if missing_stations:
        raise ValueError(f"Chưa phân công đủ công nhân cho các trạm: {', '.join(missing_stations)}")

    change_status(ma_lsx, DA_PHAT_LENH, ts=ts)
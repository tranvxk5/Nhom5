"""M6 Thiết bị, dừng máy và OEE."""
import pandas as pd

from db.database import execute, fetch_one, query_df
from services.common import minutes_between, to_dt


def record_downtime(ma_tb, bat_dau, ket_thuc, ma_nguyen_nhan, ma_lsx=None, ghi_chu=None):
    """Ghi nhận sự cố dừng máy hoặc bảo trì thiết bị."""
    if minutes_between(bat_dau, ket_thuc) <= 0:
        raise ValueError("Thời điểm kết thúc dừng máy phải sau thời điểm bắt đầu")

    tb = fetch_one("SELECT ma_tb FROM thiet_bi WHERE ma_tb = ?", (ma_tb,))
    if not tb:
        raise ValueError(f"Không tìm thấy thiết bị {ma_tb}")

    nn = fetch_one("SELECT ma_nguyen_nhan FROM nguyen_nhan_dung WHERE ma_nguyen_nhan = ?", (ma_nguyen_nhan,))
    if not nn:
        raise ValueError(f"Không tìm thấy nguyên nhân dừng {ma_nguyen_nhan}")

    return execute(
        """INSERT INTO dung_may (ma_tb, ma_lsx, thoi_diem_bat_dau, thoi_diem_ket_thuc, ma_nguyen_nhan, ghi_chu)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (ma_tb, ma_lsx, bat_dau, ket_thuc, ma_nguyen_nhan, ghi_chu),
    )


def downtime_summary():
    """Tổng phút dừng theo trạm và nguyên nhân."""
    sql = """
        SELECT tb.ma_tram, t.ten_tram, dm.ma_nguyen_nhan, nn.ten AS ten_nguyen_nhan,
               nn.nhom, nn.anh_huong_oee,
               dm.thoi_diem_bat_dau, dm.thoi_diem_ket_thuc
        FROM dung_may dm
        JOIN thiet_bi tb ON tb.ma_tb = dm.ma_tb
        JOIN tram t ON t.ma_tram = tb.ma_tram
        JOIN nguyen_nhan_dung nn ON nn.ma_nguyen_nhan = dm.ma_nguyen_nhan
    """
    df = query_df(sql)
    cols = ["ma_tram", "ten_tram", "ma_nguyen_nhan", "ten_nguyen_nhan", "nhom", "anh_huong_oee", "so_lan", "tong_phut"]
    if df.empty:
        return pd.DataFrame(columns=cols)

    df["phut"] = df.apply(lambda r: minutes_between(r["thoi_diem_bat_dau"], r["thoi_diem_ket_thuc"]), axis=1)
    grp = (
        df.groupby(["ma_tram", "ten_tram", "ma_nguyen_nhan", "ten_nguyen_nhan", "nhom", "anh_huong_oee"], as_index=False)
        .agg(so_lan=("phut", "count"), tong_phut=("phut", "sum"))
        .sort_values(["tong_phut", "ma_tram"], ascending=[False, True])
    )
    return grp


def _overlap(a0, a1, b0, b1):
    s, e = max(to_dt(a0), to_dt(b0)), min(to_dt(a1), to_dt(b1))
    return max(0.0, (e - s).total_seconds() / 60)


def calc_oee(ma_tram, tu, den):
    """OEE = A x P x Q của một trạm trong khoảng [tu, den].

    Thời gian kế hoạch = (den - tu) trừ bảo trì định kỳ (nhóm 'kế hoạch').
    A: trừ dừng máy ảnh hưởng 'khả dụng'. P: thời gian chuẩn x sản lượng / thời gian chạy.
    Q: số đạt / tổng số sản xuất.
    """
    total_window = minutes_between(tu, den)
    if total_window <= 0:
        return {
            "ma_tram": ma_tram, "thoi_gian_kh": 0.0, "dung_khong_kh": 0.0,
            "thoi_gian_chay": 0.0, "san_luong": 0, "so_dat": 0,
            "A": 0.0, "P": 0.0, "Q": 0.0, "OEE": 0.0,
        }

    # 1. Tính thời gian dừng máy giao với [tu, den]
    dm_df = query_df(
        """SELECT dm.thoi_diem_bat_dau, dm.thoi_diem_ket_thuc, nn.nhom, nn.anh_huong_oee
           FROM dung_may dm
           JOIN thiet_bi tb ON tb.ma_tb = dm.ma_tb
           JOIN nguyen_nhan_dung nn ON nn.ma_nguyen_nhan = dm.ma_nguyen_nhan
           WHERE tb.ma_tram = ?""",
        (ma_tram,),
    )
    planned_stop = 0.0
    unplanned_stop = 0.0
    for _, r in dm_df.iterrows():
        ov = _overlap(tu, den, r["thoi_diem_bat_dau"], r["thoi_diem_ket_thuc"])
        if ov <= 0:
            continue
        nhom = str(r["nhom"] or "").strip().lower()
        anh_huong = str(r["anh_huong_oee"] or "").strip().lower()
        if nhom == "kế hoạch" or anh_huong == "không tính":
            planned_stop += ov
        elif anh_huong == "khả dụng":
            unplanned_stop += ov

    thoi_gian_kh = max(0.0, total_window - planned_stop)
    thoi_gian_chay = max(0.0, thoi_gian_kh - unplanned_stop)
    A = (thoi_gian_chay / thoi_gian_kh) if thoi_gian_kh > 0 else 0.0

    # 2. Tính sản lượng, số đạt và thời gian chuẩn theo từng lô sản xuất hoàn thành tại trạm
    logs_df = query_df(
        """SELECT nk.so_luong_dat, nk.so_luong_loi, l.ma_san_pham, qt.thoi_gian_chuan_phut
           FROM nhat_ky_cong_doan nk
           JOIN lenh_san_xuat l ON l.ma_lsx = nk.ma_lsx
           JOIN quy_trinh qt ON qt.ma_san_pham = l.ma_san_pham AND qt.ma_tram = nk.ma_tram
           WHERE nk.ma_tram = ?
             AND nk.thoi_diem_ket_thuc IS NOT NULL
             AND nk.thoi_diem_bat_dau >= ?
             AND nk.thoi_diem_ket_thuc <= ?""",
        (ma_tram, tu, den),
    )

    if logs_df.empty:
        san_luong = 0
        so_dat = 0
        std_time_total = 0.0
    else:
        logs_df["tong_sp"] = logs_df["so_luong_dat"].fillna(0) + logs_df["so_luong_loi"].fillna(0)
        san_luong = int(logs_df["tong_sp"].sum())
        so_dat = int(logs_df["so_luong_dat"].fillna(0).sum())
        std_time_total = float((logs_df["tong_sp"] * logs_df["thoi_gian_chuan_phut"]).sum())

    P = (std_time_total / thoi_gian_chay) if thoi_gian_chay > 0 else 0.0
    Q = (so_dat / san_luong) if san_luong > 0 else 0.0
    OEE = A * P * Q

    return {
        "ma_tram": ma_tram,
        "thoi_gian_kh": round(thoi_gian_kh, 2),
        "dung_khong_kh": round(unplanned_stop, 2),
        "thoi_gian_chay": round(thoi_gian_chay, 2),
        "san_luong": san_luong,
        "so_dat": so_dat,
        "A": A,
        "P": P,
        "Q": Q,
        "OEE": OEE,
    }


def oee_all(tu, den):
    stations = query_df("SELECT ma_tram FROM tram ORDER BY thu_tu_tren_day_chuyen")["ma_tram"]
    return pd.DataFrame([calc_oee(s, tu, den) for s in stations])


def production_window():
    """Khoảng thời gian từ lúc trạm đầu bắt đầu đến lúc công đoạn cuối kết thúc (mặc định để tính OEE)."""
    r = query_df("SELECT MIN(thoi_diem_bat_dau) a, MAX(thoi_diem_ket_thuc) b FROM nhat_ky_cong_doan")
    return (r.a[0], r.b[0]) if r.a[0] else (None, None)
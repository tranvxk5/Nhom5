"""M5 Quản lý chất lượng."""
import pandas as pd

from db.database import execute, fetch_one, query_df
from services.common import now_str


def record_inspection(ma_lsx, ma_tram, so_mau, so_dat, ma_loi=None, so_luong_loi=0, ma_nv_qc=None, ts=None):
    """Ghi kết quả kiểm tra; số đạt + số lỗi không vượt số mẫu; có lỗi thì bắt buộc mã lỗi."""
    ts = ts or now_str()
    if so_mau <= 0:
        raise ValueError("Số mẫu kiểm tra phải lớn hơn 0")
    if so_dat < 0 or so_luong_loi < 0:
        raise ValueError("Số đạt và số lượng lỗi không được âm")
    if so_dat + so_luong_loi > so_mau:
        raise ValueError(f"Số đạt ({so_dat}) + số lỗi ({so_luong_loi}) vượt quá số mẫu ({so_mau})")
    if so_luong_loi > 0 and not ma_loi:
        raise ValueError("Khi có sản phẩm lỗi (so_luong_loi > 0), bắt buộc phải chọn mã lỗi")
    if so_luong_loi == 0:
        ma_loi = None

    lsx = fetch_one("SELECT ma_lsx FROM lenh_san_xuat WHERE ma_lsx = ?", (ma_lsx,))
    if not lsx:
        raise ValueError(f"Không tìm thấy lệnh sản xuất {ma_lsx}")

    ket_luan = "Đạt" if so_luong_loi == 0 else "Không đạt"
    return execute(
        """INSERT INTO kiem_tra_chat_luong
           (ma_lsx, ma_tram, thoi_diem, so_mau, so_dat, ma_loi, so_luong_loi, ket_luan, ma_nv_qc)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (ma_lsx, ma_tram, ts, int(so_mau), int(so_dat), ma_loi, int(so_luong_loi), ket_luan, ma_nv_qc),
    )


def pareto_defects():
    """Pareto lỗi: số lượng theo mã lỗi, sắp giảm dần, kèm tỷ lệ tích lũy."""
    sql = """
        SELECT kt.ma_loi,
               COALESCE(ml.ten_loi, kt.ma_loi) AS ten_loi,
               COALESCE(ml.ma_tram_phat_sinh, '') AS ma_tram,
               SUM(kt.so_luong_loi) AS so_luong
        FROM kiem_tra_chat_luong kt
        LEFT JOIN ma_loi ml ON ml.ma_loi = kt.ma_loi
        WHERE kt.ma_loi IS NOT NULL AND kt.so_luong_loi > 0
        GROUP BY kt.ma_loi, ml.ten_loi, ml.ma_tram_phat_sinh
        ORDER BY so_luong DESC, kt.ma_loi ASC
    """
    df = query_df(sql)
    if df.empty:
        return pd.DataFrame(columns=["ma_loi", "ten_loi", "ma_tram", "so_luong", "ty_le_pct", "tich_luy_pct"])

    tong = df["so_luong"].sum()
    df["ty_le_pct"] = (df["so_luong"] / tong * 100.0).round(2)
    df["tich_luy_pct"] = df["ty_le_pct"].cumsum().clip(upper=100.0).round(2)
    return df


def defect_rate_by_station():
    """Tỷ lệ lỗi theo trạm = số lỗi / (số đạt + số lỗi) từ nhật ký công đoạn."""
    sql = """
        SELECT t.ma_tram, t.ten_tram,
               COALESCE(SUM(nk.so_luong_dat), 0) AS tong_dat,
               COALESCE(SUM(nk.so_luong_loi), 0) AS tong_loi
        FROM tram t
        LEFT JOIN nhat_ky_cong_doan nk
               ON nk.ma_tram = t.ma_tram AND nk.thoi_diem_ket_thuc IS NOT NULL
        GROUP BY t.ma_tram, t.ten_tram, t.thu_tu_tren_day_chuyen
        ORDER BY t.thu_tu_tren_day_chuyen
    """
    df = query_df(sql)
    if df.empty:
        return pd.DataFrame(columns=["ma_tram", "ten_tram", "tong_dat", "tong_loi", "tong_san_luong", "ty_le_loi"])

    df["tong_san_luong"] = df["tong_dat"] + df["tong_loi"]
    df["ty_le_loi"] = df.apply(
        lambda r: (r["tong_loi"] / r["tong_san_luong"]) if r["tong_san_luong"] > 0 else 0.0,
        axis=1,
    )
    return df


def quality_alerts(threshold=0.05):
    """Trạm có tỷ lệ lỗi vượt ngưỡng (mặc định 5%, Bước 3 mục 5.5)."""
    df = defect_rate_by_station()
    if df.empty:
        return df
    alerts = df[df["ty_le_loi"] > threshold].copy()
    alerts["nguong_pct"] = threshold * 100.0
    alerts["ty_le_loi_pct"] = (alerts["ty_le_loi"] * 100.0).round(2)
    return alerts
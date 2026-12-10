"""M7 Báo cáo KPI và xuất báo cáo về ERP."""
import os
import pandas as pd

from db.database import fetch_one, query_df
from services import planning as P
from services.common import minutes_between, to_dt


def order_results():
    """Mỗi lệnh đã xong: thời điểm bắt đầu T1, kết thúc T5, lead time, đúng hạn hay không."""
    sql = """
        SELECT l.ma_lsx, l.ma_dh, d.ma_kh, k.ten_kh, l.ma_san_pham, s.ten_san_pham,
               l.so_luong_ke_hoach, l.so_luong_dat, l.so_luong_loi,
               d.ngay_dat, d.ngay_giao, l.trang_thai,
               (SELECT MIN(thoi_diem_bat_dau) FROM nhat_ky_cong_doan nk WHERE nk.ma_lsx = l.ma_lsx) AS bat_dau_thuc_te,
               (SELECT MAX(thoi_diem_ket_thuc) FROM nhat_ky_cong_doan nk WHERE nk.ma_lsx = l.ma_lsx) AS ket_thuc_thuc_te
        FROM lenh_san_xuat l
        JOIN don_hang d ON d.ma_dh = l.ma_dh
        JOIN khach_hang k ON k.ma_kh = d.ma_kh
        JOIN san_pham s ON s.ma_san_pham = l.ma_san_pham
        WHERE l.trang_thai IN (?, ?)
        ORDER BY l.ma_lsx
    """
    df = query_df(sql, (P.HOAN_THANH, P.DA_DONG))
    cols = [
        "ma_lsx", "ma_dh", "ten_kh", "ma_san_pham", "ten_san_pham",
        "so_luong_ke_hoach", "so_luong_dat", "so_luong_loi",
        "ngay_giao", "bat_dau_thuc_te", "ket_thuc_thuc_te",
        "lead_time_phut", "dung_han"
    ]
    if df.empty:
        return pd.DataFrame(columns=cols)

    lead_times = []
    on_times = []
    for _, r in df.iterrows():
        bd = r["bat_dau_thuc_te"]
        kt = r["ket_thuc_thuc_te"]
        if bd and kt:
            lt = round(minutes_between(bd, kt), 2)
            # Đúng hạn nếu ngày hoàn thành thực tế <= hết ngày giao hàng (23:59:59)
            due_dt = to_dt(str(r["ngay_giao"])[:10]).replace(hour=23, minute=59, second=59)
            is_on_time = to_dt(kt) <= due_dt
        else:
            lt = 0.0
            is_on_time = True
        lead_times.append(lt)
        on_times.append(is_on_time)

    df["lead_time_phut"] = lead_times
    df["dung_han"] = on_times
    return df


def kpi_summary():
    """Các chỉ số tổng hợp cho dashboard."""
    # 1. Thống kê lệnh theo trạng thái
    df_st = query_df("SELECT trang_thai, COUNT(*) AS so_luong FROM lenh_san_xuat GROUP BY trang_thai")
    lenh_theo_tt = dict(zip(df_st["trang_thai"], df_st["so_luong"])) if not df_st.empty else {}

    # 2. Tổng sản lượng thành phẩm đạt và lỗi
    res_qty = fetch_one(
        """SELECT COALESCE(SUM(so_luong_dat), 0) AS dat,
                  COALESCE(SUM(so_luong_loi), 0) AS loi
           FROM lenh_san_xuat"""
    )
    thanh_pham_dat = int(res_qty["dat"]) if res_qty else 0
    tong_loi = int(res_qty["loi"]) if res_qty else 0

    # Nếu chưa có lệnh nào hoàn thành ở trạm cuối, lấy tổng từ nhật ký công đoạn để theo dõi trực tuyến
    if thanh_pham_dat == 0 and tong_loi == 0:
        nk_qty = fetch_one(
            """SELECT COALESCE(SUM(so_luong_dat), 0) AS dat,
                      COALESCE(SUM(so_luong_loi), 0) AS loi
               FROM nhat_ky_cong_doan
               WHERE thoi_diem_ket_thuc IS NOT NULL"""
        )
        thanh_pham_dat = int(nk_qty["dat"]) if nk_qty else 0
        tong_loi = int(nk_qty["loi"]) if nk_qty else 0

    tong_sx = thanh_pham_dat + tong_loi
    ty_le_loi = (tong_loi / tong_sx) if tong_sx > 0 else 0.0

    # 3. Tỷ lệ giao hàng đúng hạn (OTD) và Lead time trung bình
    df_ord = order_results()
    if df_ord.empty:
        ty_le_dung_han = 1.0
        lead_time_tb = 0.0
    else:
        ty_le_dung_han = float(df_ord["dung_han"].mean())
        lead_time_tb = float(df_ord["lead_time_phut"].mean())

    return {
        "thanh_pham_dat": thanh_pham_dat,
        "tong_loi": tong_loi,
        "ty_le_loi": ty_le_loi,
        "lenh_theo_trang_thai": lenh_theo_tt,
        "ty_le_dung_han": ty_le_dung_han,
        "lead_time_tb_phut": round(lead_time_tb, 2),
    }


def export_erp_report(path):
    """Xuất báo cáo sản lượng, tiêu hao về ERP giả lập (CSV UTF-8)."""
    sql = """
        SELECT l.ma_lsx, l.ma_dh, d.ma_kh, k.ten_kh, l.ma_san_pham, s.ten_san_pham,
               l.so_luong_ke_hoach, l.so_luong_dat, l.so_luong_loi, l.trang_thai,
               COALESCE(
                   (SELECT SUM(gd.so_luong) FROM giao_dich_kho gd
                    WHERE gd.ma_lsx = l.ma_lsx AND gd.loai = 'xuất'),
                   0
               ) AS tong_vat_tu_xuat,
               (SELECT MIN(thoi_diem_bat_dau) FROM nhat_ky_cong_doan nk WHERE nk.ma_lsx = l.ma_lsx) AS bat_dau_thuc_te,
               (SELECT MAX(thoi_diem_ket_thuc) FROM nhat_ky_cong_doan nk WHERE nk.ma_lsx = l.ma_lsx) AS ket_thuc_thuc_te
        FROM lenh_san_xuat l
        JOIN don_hang d ON d.ma_dh = l.ma_dh
        JOIN khach_hang k ON k.ma_kh = d.ma_kh
        JOIN san_pham s ON s.ma_san_pham = l.ma_san_pham
        ORDER BY l.ma_lsx
    """
    df = query_df(sql)
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8-sig")
    return df
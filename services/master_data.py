"""M1 Dữ liệu nền: kiểm tra tính hợp lệ và tồn kho."""
import pandas as pd

from db.database import query_df


def get_stock():
    """Tồn kho hiện tại của từng vật tư = tổng so_luong_con các lô; đánh dấu dưới mức tối thiểu."""
    sql = """
        SELECT v.ma_vat_tu,
               v.ten_vat_tu,
               v.loai,
               v.don_vi,
               COALESCE(SUM(l.so_luong_con), 0) AS ton_hien_tai,
               v.ton_toi_thieu
        FROM vat_tu v
        LEFT JOIN lo_vat_tu l ON l.ma_vat_tu = v.ma_vat_tu
        GROUP BY v.ma_vat_tu, v.ten_vat_tu, v.loai, v.don_vi, v.ton_toi_thieu
        ORDER BY v.ma_vat_tu
    """
    df = query_df(sql)
    if df.empty:
        return pd.DataFrame(columns=[
            "ma_vat_tu", "ten_vat_tu", "loai", "don_vi",
            "ton_hien_tai", "ton_toi_thieu", "duoi_toi_thieu"
        ])

    df["duoi_toi_thieu"] = df["ton_hien_tai"] < df["ton_toi_thieu"]
    return df


def validate_master_data():
    """Kiểm tra logic nghiệp vụ mà khóa ngoại không bắt được. Trả về DataFrame các vấn đề."""
    issues = []

    # 1. Sản phẩm đang dùng nhưng chưa có định mức BOM
    sp_no_bom = query_df("""
        SELECT s.ma_san_pham, s.ten_san_pham
        FROM san_pham s
        LEFT JOIN bom b ON b.ma_san_pham = s.ma_san_pham
        WHERE s.trang_thai = 'đang dùng' AND b.ma_vat_tu IS NULL
    """)
    for _, r in sp_no_bom.iterrows():
        issues.append({
            "bang": "bom",
            "ma_ban_ghi": r["ma_san_pham"],
            "van_de": f"Sản phẩm '{r['ten_san_pham']}' đang dùng nhưng chưa có định mức BOM"
        })

    # 2. Sản phẩm đang dùng nhưng chưa có quy trình công nghệ (hoặc không đủ 5 trạm)
    sp_rt = query_df("""
        SELECT s.ma_san_pham, s.ten_san_pham, COUNT(q.thu_tu) AS so_tram
        FROM san_pham s
        LEFT JOIN quy_trinh q ON q.ma_san_pham = s.ma_san_pham
        WHERE s.trang_thai = 'đang dùng'
        GROUP BY s.ma_san_pham, s.ten_san_pham
    """)
    for _, r in sp_rt.iterrows():
        if r["so_tram"] == 0:
            issues.append({
                "bang": "quy_trinh",
                "ma_ban_ghi": r["ma_san_pham"],
                "van_de": f"Sản phẩm '{r['ten_san_pham']}' chưa có quy trình sản xuất"
            })
        elif r["so_tram"] < 5:
            issues.append({
                "bang": "quy_trinh",
                "ma_ban_ghi": r["ma_san_pham"],
                "van_de": f"Sản phẩm '{r['ten_san_pham']}' mới khai báo {r['so_tram']}/5 trạm"
            })

    # 3. Trạm sản xuất chưa có thiết bị hoặc chưa có công nhân đạt kỹ năng mức 3
    tram_check = query_df("""
        SELECT t.ma_tram, t.ten_tram,
               (SELECT COUNT(*) FROM thiet_bi tb WHERE tb.ma_tram = t.ma_tram) AS so_tb,
               (SELECT COUNT(*) FROM ky_nang kn
                JOIN nhan_vien nv ON nv.ma_nv = kn.ma_nv
                WHERE kn.ma_tram = t.ma_tram AND nv.vai_tro = 'công nhân' AND kn.muc_thanh_thao = 3) AS so_cn_bac3
        FROM tram t
    """)
    for _, r in tram_check.iterrows():
        if r["so_tb"] == 0:
            issues.append({
                "bang": "thiet_bi",
                "ma_ban_ghi": r["ma_tram"],
                "van_de": f"Trạm {r['ma_tram']} ({r['ten_tram']}) chưa có thiết bị nào"
            })
        if r["so_cn_bac3"] == 0:
            issues.append({
                "bang": "ky_nang",
                "ma_ban_ghi": r["ma_tram"],
                "van_de": f"Trạm {r['ma_tram']} ({r['ten_tram']}) chưa có công nhân lành nghề mức 3"
            })

    # 4. Vật tư tồn kho thấp hơn mức tối thiểu
    stock = get_stock()
    low_stock = stock[stock["duoi_toi_thieu"]]
    for _, r in low_stock.iterrows():
        issues.append({
            "bang": "lo_vat_tu",
            "ma_ban_ghi": r["ma_vat_tu"],
            "van_de": f"Vật tư '{r['ten_vat_tu']}' tồn ({r['ton_hien_tai']}) thấp hơn mức tối thiểu ({r['ton_toi_thieu']})"
        })

    # 5. Lô vật tư có số lượng còn vượt quá số lượng nhập ban đầu
    bad_lots = query_df("SELECT ma_lo, so_luong_nhap, so_luong_con FROM lo_vat_tu WHERE so_luong_con > so_luong_nhap")
    for _, r in bad_lots.iterrows():
        issues.append({
            "bang": "lo_vat_tu",
            "ma_ban_ghi": r["ma_lo"],
            "van_de": f"Số lượng còn ({r['so_luong_con']}) lớn hơn số lượng nhập ({r['so_luong_nhap']})"
        })

    if not issues:
        return pd.DataFrame(columns=["bang", "ma_ban_ghi", "van_de"])
    return pd.DataFrame(issues)
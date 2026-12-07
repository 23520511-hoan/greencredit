# Báo cáo khảo sát dữ liệu – sprint e0 (mốc G1, 20/12/2026)

Nhóm G15 GreenCredit · chạy ngày 07/12/2026 bằng `e0/lc_audit.py` (phiên bản 1.0) · chưa huấn luyện mô hình mới nào.

## Kết luận

Lending Club (PA1) đạt mọi tiêu chí G1 đo được bằng số. Còn hai việc phải làm tay trước khi chốt PA1: chép điều khoản vào `terms.md`, và một thành viên xác nhận bảng phân loại biến (`feature_audit.csv`, cột `reviewed_by`).

## Nguồn

| Mục | Giá trị |
| --- | --- |
| File | `archive.zip` (Kaggle, wordsforthewise/lending-club), member `accepted_2007_to_2018Q4.csv.gz` |
| SHA-256 | `b412cf8d26e30a6302cd5665f03d772987368ff15404e6987a5f910a0981da20` |
| Kích thước | 1.356.507.910 byte; 2.260.668 khoản vay; 151 cột |
| Thời gian | phát hành 2007–2018; ngày thanh toán cuối cùng trong dữ liệu 03/2019 |

## Phân loại biến (`feature_audit.csv`)

151/151 cột đã được xếp nhóm. Bản duyệt đầu (ghi `Claude (draft) – confirm`) đề xuất:

| Đề xuất | Số cột | Ý nghĩa |
| --- | --- | --- |
| feature | 26 | có tại lúc xét duyệt và có từ 2007 (thiếu ≤ 5% năm 2007) |
| feature_derived | 1 | `earliest_cr_line` → số năm lịch sử tín dụng tại `issue_d` |
| exclude_late | 51 | trường tín dụng chưa có năm 2007; năm bắt đầu cần kiểm tra trước khi dùng; không nằm trong khung train 2009–2012 |
| exclude_joint | 15 | trường người đồng vay, thiếu > 85%, chỉ có từ 2015–2017 |
| benchmark_only | 10 | quyết định của LendingClub (grade, sub_grade, int_rate, installment, funded_amnt…) |
| forbidden (LGD only) | 39 | sau giải ngân (total_pymnt, recoveries, last_pymnt_d, last_fico_*, hardship_*, settlement_*…) |
| drop / label / split_key | 7 / 1 / 1 | định danh và văn bản; `loan_status`; `issue_d` |

Cần người duyệt xác nhận ba điểm: (1) `fico_range_high` = `fico_range_low` + 4, chỉ giữ một; (2) `mths_since_last_*` thiếu nghĩa là "không có sự kiện", mã hóa bằng cờ, không điền số; (3) `verification_status` được xếp là quyết định của LendingClub.

## Nhãn (`label_counts.csv`)

Vỡ nợ (1): Charged Off 268.559, Default 40, "Does not meet the credit policy. Status: Charged Off" 761. Trả xong (0): Fully Paid 1.076.751 và 1.988 khoản "Does not meet…". Bỏ: Current 878.317, Late 25.816, In Grace Period 8.436. 2.749 khoản "Does not meet the credit policy" được giữ kèm cờ riêng.

## Cohort và cỡ mẫu (`cohorts.csv`, `test_year_sizes.csv`)

Khoản 36 tháng đã đáo hạn và có nhãn, theo năm phát hành:

| Năm | Khoản vay | Tỷ lệ vỡ nợ |
| --- | --- | --- |
| 2009 | 5.281 | 13,7% |
| 2010 | 9.156 | 10,9% |
| 2011 | 14.101 | 10,6% |
| 2012 | 43.470 | 13,6% |
| 2013 | 100.422 | 12,3% |
| 2014 | 162.570 | 13,7% |
| 2015 | 283.026 | 14,9% |

Hai năm test 2014 và 2015 vượt xa mức 20.000. Cohort 2016 chỉ đáo hạn 25%, 2017–2018 chưa đáo hạn: tỷ lệ vỡ nợ của các khoản đã có nhãn trong những năm này bị lệch (thầy đã cảnh báo), nên không dùng làm năm test. Tỷ lệ vỡ nợ tăng từ 2013 đến 2015 (12,3% → 14,9%): có trôi theo thời gian, đúng điều RQ3 cần đo.

Đề xuất chia: train 2009–2012 (72.008 khoản), validation 2013, test 2014 và 2015; khoản 60 tháng để phân tích phụ.

## LGD (`lgd_by_grade.csv`)

LGD = (EAD − recoveries) / EAD, EAD = funded_amnt − total_rec_prncp, cắt về [0; 1]. LGD trung bình 0,89 ở mọi hạng (A 0,894 đến G 0,885; trung vị 0,89–0,94): khoản vay tiêu dùng không thế chấp gần như mất hết khi vỡ nợ. Theo năm, LGD thấp nhất 2013–2015 (0,87–0,88); 2017–2018 cao (0,92–0,97) vì việc thu hồi chưa xong, nên chỉ ước lượng LGD trên cohort đã đáo hạn.

## Tương quan vỡ nợ, ước lượng sơ bộ (`rho_preliminary.csv`)

Từ 31 cohort quý 36 tháng đã đáo hạn (2008Q1–2016Q1, mỗi cohort ≥ 500 khoản): ρ ≈ 0,012 (bootstrap 95%: 0,005–0,022). Con số này nhỏ hơn nhiều so với ρ = 0,10 giả định ở tuần 5. Đây là ước lượng theo moment, còn chứa nhiễu nhị thức và thay đổi chính sách xét duyệt của LendingClub qua các năm, nên xem là cận trên; ước lượng hợp lý cực đại theo Vasicek làm ở Y5.

## Việc còn lại trước G1

- [ ] Quang: chép điều khoản Lending Club và Home Credit vào `terms.md` (T04).
- [ ] Một thành viên xác nhận `feature_audit.csv` (sửa `reviewed_by` thành tên mình).
- [ ] Xem Home Credit CRMS: truy cập, quy định cuộc thi, cột thời gian (T03).
- [ ] Ghi số năm xuất hiện của các cột `exclude_late` (chạy lại script với thống kê thiếu theo từng năm) trước Y1.

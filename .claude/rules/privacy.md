# Thông tin cá nhân và bí mật

- Cột cá nhân (tên người, email, điện thoại, địa chỉ, mã bưu chính, IP, tọa độ, ngày sinh, số giấy tờ): mặc định
  KHÔNG nạp — không liệt kê trong `model.yaml`. Chỉ nạp khi người dùng đồng ý và ghi lý do vào `status.md`.
- `profile.json`/`profile.md` được commit: giá trị mẫu của cột cá nhân phải bị che (`datakit/profile.py` tự che
  cột bị đánh dấu). Cột cá nhân mà profile không nhận ra (vd. tên người đứng tên quảng cáo) thì che tay.
- Không gửi dữ liệu, tên, email của người dùng ra dịch vụ ngoài.
- Các file `.env` (gốc repo, `librechat/`) chứa mật khẩu/khóa API: không commit, không in nội dung ra.
  Ép bằng máy: hook chặn đưa các file này vào git và bắt duyệt khi sửa chúng.

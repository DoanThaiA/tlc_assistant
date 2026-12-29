# Triển khai

## Đưa ra Internet (bắt buộc với claude.ai / mobile)

claude.ai gọi tới server từ cloud của Anthropic, nên server phải có **URL HTTPS công khai**.

Cách khuyên dùng là triển khai lên VPS bằng Docker Compose (mục dưới). Muốn thử nhanh trên máy thì dùng Cloudflare Tunnel:
`cloudflared tunnel --url http://127.0.0.1:8000`, nó trả về một URL `https://xxx.trycloudflare.com` tạm thời.

## Triển khai lên VPS (Docker Compose + Nginx)

Hệ thống gồm 3 container:

| Container | Vai trò |
|---|---|
| `app` | MCP server. CSDL nằm trong volume `reports-data` |
| `nginx` | Nhận HTTPS ở cổng 443, chuyển tiếp vào `app`. Log của nginx không ghi query string nên API key không bị lưu |
| `certbot` | Xin chứng chỉ Let's Encrypt và tự gia hạn; nginx tự nạp lại chứng chỉ mỗi 6 giờ |

**Chuẩn bị:**

- VPS Ubuntu/Debian, mở cổng 80 và 443.
- Một domain (vd `mcp.congty.vn`) có bản ghi DNS **A** trỏ về IP của VPS. Nếu dùng Cloudflare thì để chế độ *DNS only* (đám mây xám) khi xin chứng chỉ lần đầu.
- Docker:

  ```bash
  curl -fsSL https://get.docker.com | sh
  ```

**Bước 1 — Chép code lên VPS.** Trên máy Windows, trong thư mục dự án (PowerShell):

```powershell
tar -czf ..\email-report-mcp.tgz --exclude=.venv --exclude=data --exclude=.env --exclude=backups --exclude=__pycache__ .
```

```powershell
scp ..\email-report-mcp.tgz root@IP_VPS:/opt/
```

**Bước 2 — Cài đặt trên VPS:**

```bash
mkdir -p /opt/email-report-mcp && tar -xzf /opt/email-report-mcp.tgz -C /opt/email-report-mcp
```

Nếu đã sửa file trên Windows, đổi xuống dòng CRLF → LF trước khi chạy (không hại gì nếu đã đúng):

```bash
cd /opt/email-report-mcp && sed -i 's/\r$//' deploy.sh docker-compose.yml Dockerfile .env.example nginx/templates/*.template
```

```bash
cd /opt/email-report-mcp && bash deploy.sh
```

Script hỏi domain và email (cho Let's Encrypt), tự sinh API key vào `.env`, build image, xin chứng chỉ HTTPS và chạy cả 3 container.
Cuối cùng script in ra URL connector cho claude.ai cùng `SERVER_URL`/`API_KEY` cho Apps Script.

**Cập nhật code:** chép bản mới đè lên như bước 1–2 rồi chạy lại `bash deploy.sh`. Dữ liệu và chứng chỉ nằm trong volume nên được giữ nguyên.

**Vận hành:**

| Lệnh | Việc |
|---|---|
| `bash deploy.sh status` | Xem trạng thái container, kiểm tra HTTPS, in lại URL connector |
| `bash deploy.sh logs` | Xem log app (API key đã được che `key=***`) |
| `bash deploy.sh backup` | Sao lưu CSDL ra `backups/reports-YYYYMMDD-HHMMSS.db` |
| `bash deploy.sh restore backups/xxx.db` | Khôi phục CSDL |
| `docker compose logs nginx certbot` | Xem log HTTPS và gia hạn chứng chỉ |

Nên đặt lịch sao lưu hằng ngày, ví dụ `crontab -e` rồi thêm dòng:

```
0 23 * * * cd /opt/email-report-mcp && bash deploy.sh backup >/dev/null 2>&1
```

**Nếu VPS đã có Nginx chạy sẵn trên host** (đang dùng cổng 80/443 cho web khác) — triển khai qua GitHub:

```bash
git clone https://github.com/DoanThaiA/tlc_assistant.git /opt/tlc_assistant && cd /opt/tlc_assistant
```

```bash
bash deploy.sh app
```

Lệnh trên hỏi domain, tự sinh API key + mật khẩu quản trị, chạy app ở `127.0.0.1:8000` (không đụng cổng 80/443).
Sau đó gắn site vào nginx của host bằng [nginx/host-tlc.mcv.network.conf](../nginx/host-tlc.mcv.network.conf)
(đổi `server_name` nếu dùng domain khác) và xin chứng chỉ bằng `certbot --nginx -d <domain>`.

Cập nhật code về sau: push lên GitHub, rồi trên VPS chạy `bash deploy.sh update` (git pull + build lại app, giữ dữ liệu).

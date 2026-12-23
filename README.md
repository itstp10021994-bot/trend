# Xu hướng giáo dục Việt Nam

Dashboard tổng hợp tự động những gì mọi người quan tâm về giáo dục. GitHub Actions thu thập dữ liệu mỗi 3 giờ, lưu lịch sử vào repo; mỗi lần lưu, Vercel tự xuất bản lại trang. Không cần máy chủ, không cần cài thư viện.

## Nguồn dữ liệu

| Nguồn | Đo điều gì | Cần khóa |
|---|---|---|
| Google Trends (RSS, Việt Nam và 15 tỉnh, thành) | Từ khóa đang được tìm nhiều | Không |
| Google News (RSS) | Số bài báo theo chủ đề và từ khóa | Không |
| RSS giáo dục của VnExpress, Thanh Niên, Dân trí | Tin mới | Không |
| Kênh YouTube báo chí, giáo dục (feed công khai) | Lượt xem video về giáo dục | Không |
| App Store Việt Nam, mục Giáo dục | Ứng dụng học tập được tải nhiều | Không |
| Wikimedia Pageviews API | Lượt tra cứu Wikipedia tiếng Việt | Không |
| Gợi ý tìm kiếm Google (không có tài liệu chính thức) | Câu mọi người hay tìm | Không |
| YouTube Data API v3 | Video nhiều lượt xem trên toàn YouTube, ngoài các kênh theo dõi | Có, miễn phí |

Facebook, TikTok và Zalo không mở dữ liệu xu hướng công khai cho đơn vị tại Việt Nam, nên chưa được hỗ trợ. Thêm kênh YouTube ở `youtube_channels` trong `collector/config.json`.

## Bật tự động cập nhật

1. Trên Vercel: **Add New → Project**, chọn repo này rồi bấm **Deploy**. Cấu hình đã có trong `vercel.json`. Production Branch phải là nhánh mặc định của repo.
2. **Actions → Cập nhật dữ liệu → Run workflow** để chạy lần đầu. Các lần sau chạy theo lịch. Lịch chỉ hoạt động khi workflow nằm trên nhánh mặc định.
3. Tùy chọn, để bật YouTube: tạo khóa YouTube Data API v3 trong Google Cloud, rồi lưu ở **Settings → Secrets and variables → Actions** với tên `YOUTUBE_API_KEY`.

## Chạy trên máy

```bash
python3 collector/collect.py
python3 -m http.server 8000 --directory site
```

Sau đó mở http://localhost:8000.

## Tùy chỉnh

Sửa `collector/config.json` để đổi chủ đề, từ khóa, bài Wikipedia và nguồn RSS. `needs_edu_context` liệt kê các từ dễ nhầm, chỉ được tính khi tiêu đề còn có một từ trong `edu_context`.

Khi thêm từ khóa, tin cũ không được tải lại. Muốn tải lại 60 ngày, xóa `data/news_windows.json` rồi chạy bộ thu thập.

Chạy kiểm thử: `python3 -m unittest discover -s tests`

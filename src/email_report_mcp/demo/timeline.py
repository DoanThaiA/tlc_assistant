"""Mốc thời gian của dữ liệu demo: mọi thứ tính lùi / tiến từ HÔM NAY nên lúc nào mở demo cũng thấy dữ liệu mới."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from ..config import settings

# Ngày công ty mẫu nghỉ: lễ cố định hằng năm và đợt nghỉ Tết 2027
HOLIDAYS = ["01-01", "04-30", "05-01", "09-02", "2027-02-05", "2027-02-08", "2027-02-09", "2027-02-10"]


def is_work_day(d: date) -> bool:
    return d.isoweekday() in settings.work_days and not {f"{d:%m-%d}", d.isoformat()} & set(HOLIDAYS)


class Timeline:
    def __init__(self, now: datetime):
        self.now = now
        self.today: date = now.date()

    def work_day(self, offset: int) -> date:
        """offset < 0: ngày làm việc thứ n trước hôm nay; > 0: sau hôm nay; 0 = hôm nay (kể cả cuối tuần)."""
        d, step = self.today, 1 if offset > 0 else -1
        left = abs(offset)
        while left:
            d += timedelta(days=step)
            left -= is_work_day(d)
        return d

    def at(self, offset: int, hm: str) -> datetime:
        """Giờ hm của ngày làm việc offset. Mốc của hôm nay mà chưa tới thì dồn về trước hiện tại, giữ thứ tự."""
        h, m = (int(x) for x in hm.split(":"))
        d = self.work_day(offset)
        t = datetime(d.year, d.month, d.day, h, m, tzinfo=settings.timezone)
        if offset == 0 and t > self.now:
            midnight = self.now.replace(hour=0, minute=0, second=0, microsecond=0)
            room = (self.now - midnight) * 0.98
            t = midnight + room * ((h * 60 + m) / (24 * 60))
        return t.replace(second=0, microsecond=0)

    def due(self, offset: int, hm: str) -> datetime:
        """Hạn trong tương lai (hoặc quá khứ): không dồn."""
        h, m = (int(x) for x in hm.split(":"))
        d = self.work_day(offset)
        return datetime(d.year, d.month, d.day, h, m, tzinfo=settings.timezone)

    def dm(self, offset: int) -> str:
        """'31/12' — để viết trong nội dung thư."""
        d = self.work_day(offset)
        return f"{d.day:02d}/{d.month:02d}"

from datetime import date, datetime, timedelta, timezone
from typing import Literal
from pydantic import Field, field_validator, model_validator
from backend.tools.registry import Inputs


class DayRequest(Inputs):
    day: str = Field(default='', max_length=10)
    utc_offset_minutes: int = Field(default=-420, ge=-840, le=840)
    work_start: int = Field(default=9, ge=0, le=22)
    work_end: int = Field(default=17, ge=1, le=23)

    @field_validator('day')
    @classmethod
    def valid_day(cls, value):
        if value:
            date.fromisoformat(value)
        return value

    def dates(self, now=None):
        tz = timezone(timedelta(minutes=self.utc_offset_minutes))
        current = (now or datetime.now(timezone.utc)).astimezone(tz)
        day = date.fromisoformat(self.day) if self.day else current.date()
        return day, tz, current

    @model_validator(mode='after')
    def work_window(self):
        if self.work_end <= self.work_start:
            raise ValueError('Workday end must be later than start')
        return self


class TaskInput(Inputs):
    title: str = Field(min_length=1, max_length=300)
    due_at: str | None = Field(default=None, max_length=50)
    priority: Literal['high', 'normal', 'low'] = 'normal'
    estimated_minutes: int = Field(default=30, ge=5, le=480)
    project_id: int | None = Field(default=None, ge=1)
    approved: bool

    @field_validator('due_at')
    @classmethod
    def due(cls, value):
        if value is None:
            return None
        if len(value) == 10:
            return date.fromisoformat(value).isoformat()
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('Due date-time must include a timezone offset')
        return parsed.isoformat()


class ProjectInput(Inputs):
    name: str = Field(min_length=1, max_length=200)
    approved: bool


class Completion(Inputs):
    completed: bool
    approved: bool


class ProductivitySettings(Inputs):
    enabled: bool
    use_calendar: bool = False
    use_classroom: bool = False
    use_memory: bool = False
    approved: bool

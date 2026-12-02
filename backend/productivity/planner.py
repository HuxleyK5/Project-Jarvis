"""Deterministic prioritization/scheduling over real records, with labelled estimates."""

from datetime import date, datetime, time, timedelta


def due_date(value, tz):
    if not value:
        return None
    try:
        return date.fromisoformat(value) if len(value) == 10 else datetime.fromisoformat(value.replace('Z', '+00:00')).astimezone(tz).date()
    except (ValueError, TypeError):
        return None


def prioritize(items, day, tz):
    def key(item):
        due = due_date(item.get('due_at'), tz)
        urgency = 0 if due and due < day else 1 if due == day else 2
        priority = {'high': 0, 'normal': 1, 'low': 2}.get(item.get('priority'), 1)
        return urgency, priority, due or date.max, item['title'].casefold(), str(item['id'])
    result = []
    for item in sorted(items, key=key):
        due = due_date(item.get('due_at'), tz)
        reason = 'Past due date' if due and due < day else 'Due on selected day' if due == day else 'Upcoming deadline' if due else 'No due date provided'
        result.append({**item, 'priority_reason': reason + ('; Classroom completion unknown' if item['source'] == 'classroom' else '')})
    return result


def schedule(items, events, request, calendar_known, now=None):
    day, tz, current = request.dates(now)
    start = datetime.combine(day, time(request.work_start), tz)
    end = datetime.combine(day, time(request.work_end), tz)
    if end <= start:
        return {'blocks': [], 'unscheduled': [item['id'] for item in items], 'provisional': True,
                'assumptions': ['Work-window end must be later than start.']}
    if day == current.date():
        start = max(start, current.replace(second=0, microsecond=0) + timedelta(minutes=1))
    busy, uncertain = [], False
    for event in events:
        if event.get('status') == 'cancelled' or event.get('transparency') == 'transparent':
            continue
        try:
            if event.get('start', {}).get('date'):
                a = datetime.combine(date.fromisoformat(event['start']['date']), time.min, tz)
                b = datetime.combine(date.fromisoformat(event['end']['date']), time.min, tz)
            else:
                a = datetime.fromisoformat(event['start']['dateTime'].replace('Z', '+00:00')).astimezone(tz)
                b = datetime.fromisoformat(event['end']['dateTime'].replace('Z', '+00:00')).astimezone(tz)
            if b <= a:
                raise ValueError()
            busy.append((a, b))
        except (KeyError, ValueError, TypeError):
            uncertain = True
    busy.sort()
    blocks, unscheduled = [], []
    cursor = start
    for item in items[:100]:
        duration = timedelta(minutes=item.get('estimated_minutes', 30))
        for a, b in busy:
            if cursor + duration <= a:
                break
            if cursor < b and cursor + duration > a:
                cursor = b
        if cursor + duration > end:
            unscheduled.append(item['id'])
            continue
        blocks.append({'id': item['id'], 'title': item['title'], 'source': item['source'],
                       'start': cursor.isoformat(), 'end': (cursor + duration).isoformat(),
                       'duration_basis': 'User task estimate' if item['source'] == 'local' else 'Assumed 30 minutes; adjust before relying on this',
                       'completion_unknown': item['source'] == 'classroom'})
        cursor += duration
    unscheduled.extend(item['id'] for item in items[100:])
    return {'blocks': blocks, 'unscheduled': unscheduled, 'provisional': not calendar_known or uncertain,
            'assumptions': ['Suggestions only; nothing was added to Calendar.',
                            'Work window and fixed UTC offset are provided by the dashboard.',
                            'Classroom completion is not checked; suggested assignment blocks may be unnecessary.']
                           + ([] if calendar_known and not uncertain else ['Calendar coverage is unavailable/partial; these blocks may conflict with real events.'])}

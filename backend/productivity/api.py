from datetime import timedelta
from fastapi import APIRouter, Depends, Request
from pydantic import Field
from backend.automation.models import WorkflowPlan
from backend.productivity.commands import interpret
from backend.productivity.models import DayRequest, TaskInput, ProjectInput, Completion, ProductivitySettings
from backend.tools.api import authorized
from backend.tools.registry import Inputs

router = APIRouter(prefix='/productivity', tags=['Productivity'], dependencies=[Depends(authorized)])


class ImportAssignment(Inputs):
    snapshot_id: str = Field(max_length=36)
    assignment_id: str = Field(max_length=450)
    approved: bool


class Approval(Inputs):
    approved: bool


class Command(DayRequest):
    text: str = Field(min_length=1, max_length=4000)


@router.get('/settings')
async def settings(request: Request):
    return request.app.state.productivity.store.settings()


@router.put('/settings')
async def configure(body: ProductivitySettings, request: Request):
    service = request.app.state.productivity
    value = service.store.configure(body)
    service.snapshots.clear()
    return value


@router.post('/overview')
async def overview(body: DayRequest, request: Request):
    return await request.app.state.productivity.overview(body)


@router.post('/tasks')
async def add_task(body: TaskInput, request: Request):
    return request.app.state.productivity.store.add_task(body)


@router.put('/tasks/{task_id}/completion')
async def complete(task_id: int, body: Completion, request: Request):
    return request.app.state.productivity.store.complete(task_id, body.completed, body.approved)


@router.post('/projects')
async def add_project(body: ProjectInput, request: Request):
    return request.app.state.productivity.store.add_project(body.name, body.approved)


@router.post('/projects/from-memory/{memory_id}')
async def import_project(memory_id: int, body: Approval, request: Request):
    return request.app.state.productivity.import_project(memory_id, body.approved)


@router.post('/tasks/from-assignment')
async def import_assignment(body: ImportAssignment, request: Request):
    return request.app.state.productivity.import_assignment(body.snapshot_id, body.assignment_id, body.approved)


@router.post('/workflow')
async def workflow(body: DayRequest, request: Request):
    return request.app.state.automation.create(WorkflowPlan(outcome='Read an actual-data productivity overview',
        steps=[{'tool': 'productivity_overview', 'arguments': body.model_dump()}]))


@router.post('/command')
async def command(body: Command, request: Request):
    result = interpret(body.text)
    if result['intent'] in {'unhandled', 'clarify', 'add_task'}:
        return result
    query = DayRequest(**body.model_dump(exclude={'text'}))
    # Spoken "tomorrow" is relative to today, never to a stale previously selected date.
    if result['intent'] == 'schedule':
        day, _, _ = DayRequest(utc_offset_minutes=query.utc_offset_minutes).dates()
        query.day = (day + timedelta(days=1 if result.get('tomorrow') else 0)).isoformat()
    elif result['intent'] == 'overview':
        query.day = ''
    snapshot = await request.app.state.productivity.overview(query)
    message = snapshot['summary']
    if result['intent'] == 'projects':
        message = 'Local project overview: ' + ('; '.join(f"{item['name']}: {item['completed']} of {item['total']} tracked tasks complete" if item['total'] else f"{item['name']}: progress unknown, no tracked tasks" for item in snapshot['projects'][:10]) or 'No tracked local projects.')
        message += ' Approved memory project references: ' + str(len(snapshot['saved_projects'])) + '. See source availability in the dashboard.'
    elif result['intent'] == 'assignments':
        entries = [f"{item['title']} in {group['name']}, due {item['due_at'] or 'unknown'}" for group in snapshot['classes'] for item in group['assignments']][:10]
        message = ('Retrieved assignments: ' + '; '.join(entries) if entries else 'No assignments returned. Classroom source: ' + snapshot['sources']['classroom']['status']) + '. Completion status is unknown; this is not proof that no other assignments exist.'
    elif result['intent'] == 'schedule':
        message = 'Suggested schedule for ' + snapshot['day'] + ': ' + ('; '.join(f"{item['start'][11:16]} to {item['end'][11:16]} {item['title']}" for item in snapshot['schedule']['blocks'][:8]) or 'No work blocks fit or no responsibilities were available.')
        message += ' Suggestions only; nothing added to Calendar. ' + ('Calendar coverage is incomplete, so conflicts may exist.' if snapshot['schedule']['provisional'] else 'Checked against retrieved Calendar events.')
    return {**result, 'overview': snapshot, 'message': message}

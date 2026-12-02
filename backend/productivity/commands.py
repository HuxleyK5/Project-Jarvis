"""Small deterministic voice/text intent router. No model can authorize task writes."""

import re


def interpret(text):
    value = re.sub(r'^(?:hey\s+)?jarvis[\s,:.!]*', '', text.strip(), flags=re.I).strip()
    lower = value.casefold().rstrip('.?!')
    tomorrow = 'tomorrow' in lower
    if lower in {'add this to my task list', 'add that to my task list', 'add to my task list'}:
        return {'intent': 'clarify', 'message': 'What is the task title? Nothing has been saved. Say: Add Read chapter three to my task list.'}
    match = re.fullmatch(r'add\s+(.+?)\s+to my task list[.!]?', value, re.I) or re.fullmatch(r'add (?:a )?task\s*[:\-]?\s+(.+)', value, re.I)
    if match:
        title = match.group(1).strip()
        if len(title) > 300:
            return {'intent': 'clarify', 'message': 'Use a task title of at most 300 characters. Nothing was saved.'}
        return {'intent': 'add_task', 'draft': title, 'message': 'Task prepared for review. Confirm Save approved task in Productivity; nothing has been saved yet.'}
    if lower in {'what do i have to do today', 'what do i need to do today', 'show my daily overview', 'show me my daily overview', 'what is on my schedule today'}:
        return {'intent': 'overview'}
    if lower in {'show me my upcoming assignments', 'show my upcoming assignments', 'show me my assignments', 'show my deadlines'}:
        return {'intent': 'assignments'}
    if lower in {'organize my schedule for tomorrow', 'organise my schedule for tomorrow', 'plan my day tomorrow', 'organize my schedule for today', 'plan my day today'}:
        return {'intent': 'schedule', 'tomorrow': tomorrow}
    if lower in {'give me an overview of my projects', 'show my projects', 'show me my projects'}:
        return {'intent': 'projects'}
    return {'intent': 'unhandled'}

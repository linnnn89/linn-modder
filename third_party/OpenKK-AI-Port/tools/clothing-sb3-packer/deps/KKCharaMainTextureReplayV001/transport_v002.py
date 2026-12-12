"""Wait for a complete controller response without resubmitting a command."""
import copy
import json
import time
from pathlib import Path


class CompleteResponseTransport:
    def __init__(self, controller_root, core, timeout=60.0):
        self.root = Path(controller_root).expanduser().resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.core = core
        self.timeout = float(timeout)

    def call(self, action, fields=None):
        command_path = self.root / 'command.json'
        if command_path.exists():
            raise FileExistsError(f'A controller command is already pending: {command_path}')
        command_id = f'accepted-restore-{self.core._safe_name(action)}-{time.time_ns()}'
        command = {'schema': self.core.COMMAND_SCHEMA, 'commandId': command_id, 'action': action}
        command.update(copy.deepcopy(fields or {}))
        response_path = self.root / 'responses' / f'{command_id}.json'
        self.core._atomic_json(command_path, command)
        deadline = time.monotonic() + self.timeout
        last_read_error = None
        while time.monotonic() < deadline:
            if response_path.is_file():
                try:
                    response = json.loads(response_path.read_text(encoding='utf-8-sig'))
                except (json.JSONDecodeError, UnicodeDecodeError, PermissionError) as error:
                    # The installed plugin publishes the response directly. A
                    # partially written file is not evidence that the command
                    # failed. Keep reading this ID; never send the action twice.
                    last_read_error = error
                else:
                    if not isinstance(response, dict) or response.get('schema') != self.core.RESPONSE_SCHEMA or response.get('commandId') != command_id:
                        raise ValueError(f'Invalid controller response: {response_path}')
                    if not response.get('success'):
                        raise RuntimeError(str(response.get('error') or f'Controller action failed: {action}'))
                    return command, response, response_path
            time.sleep(0.1)
        message = f'Controller response timed out; command was not resubmitted: {response_path}'
        if last_read_error:
            message += f' (last read: {last_read_error})'
        raise TimeoutError(message)

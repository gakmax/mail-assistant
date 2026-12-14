"""AI 엔진 연결 — the two CLIs' login state, and the one login a screen can run.

Beside updater.py and usage.py for the same reasons: both windows read it, the state
has to outlive the page that started it, and nothing here imports a toolkit, so the
tests drive every state off Windows. The process itself is `launch`, injected, exactly
as Meter takes `read`.

What it replaces is a terminal window. 로그인 opened a console running `codex login`,
and then the app knew nothing: the reader finished in the browser, came back, and had
to find 점검 on another screen to learn whether it had worked. Here the CLI runs with
no window, the screen shows the URL it printed (and a box for the code, if it asks for
one), and the end of the process is the signal to look again.
"""
import re
import threading
import time

# How long a login may sit unfinished. Long enough to find a password, short enough
# that a tab somebody forgot about does not hold a process for the rest of the day.
LOGIN_SECONDS = 600
IDLE, WAITING, DONE, FAILED = 'idle', 'waiting', 'done', 'failed'

READY, NEEDS_LOGIN, MISSING, UNKNOWN = 'ready', 'login', 'missing', 'unknown'
# What a person types to install each CLI. Shown with a copy button rather than run:
# a button that pipes a script off the internet into PowerShell is not one to hide
# behind a single press.
INSTALL = {'codex': 'npm install -g @openai/codex',
           'claude': 'irm https://claude.ai/install.ps1 | iex'}

ANSI = re.compile(r'\x1b\[[0-9;?]*[ -/]*[@-~]|\x1b\][^\x07]*\x07')
URL = re.compile(r'https://[^\s"\'<>\x1b]+')
# A CLI that cannot catch the browser's redirect asks for the code by hand instead.
ASKS = re.compile(r'paste|code|코드', re.IGNORECASE)


def clean(text):
    return ANSI.sub('', text or '')


def find_url(text):
    """The first https URL in what the CLI printed, trailing punctuation off."""
    found = URL.search(clean(text))
    return found.group(0).rstrip('.,);]') if found else ''


def asks_code(text):
    """Does the output after the URL ask for something to be pasted back?"""
    return bool(ASKS.search(clean(text)))


def status_view(status):
    """(tone, text) for one engine's row. Pure — the screens only choose the colour.

    tone is one of READY / NEEDS_LOGIN / MISSING / UNKNOWN, and each gets one sentence:
    a reader who sees 로그인 필요 has to know whether it means 'press 로그인' or
    'install something first', which is the whole difference between the two.
    """
    status = status or {}
    state = status.get('state') or UNKNOWN
    if state == READY:
        plan = status.get('plan') or ''
        return READY, f'연결됨 · {plan}' if plan else '연결됨'
    if state == MISSING:
        return MISSING, '설치 안 됨'
    if state == NEEDS_LOGIN:
        return NEEDS_LOGIN, '로그인 필요'
    return UNKNOWN, '확인하지 못했어요'


def auto_engine(chosen, statuses):
    """The engine to pick for somebody who never picked one, or None.

    Only when the choice is genuinely unmade (`chosen` is not an engine) and exactly one
    engine is ready: with both ready the default stands, and with neither there is
    nothing to pick — guessing there would only move the failure somewhere else.
    """
    if str(chosen or '').strip().lower() in ('codex', 'claude'):
        return None
    ready = [engine for engine, status in (statuses or {}).items()
             if (status or {}).get('state') == READY]
    return ready[0] if len(ready) == 1 else None


class Login:
    """One login at a time, for the whole process. The screens poll `revision`.

    `launch(engine)` returns a Popen-like object with binary `stdout`/`stdin`, `wait`,
    `poll` and `kill`. A second start while one is waiting is refused rather than
    queued — two browser tabs completing two logins is how an account ends up with the
    one nobody meant.
    """

    def __init__(self, launch=None, timeout=LOGIN_SECONDS):
        self.launch = launch
        self.timeout = timeout
        self.engine = ''
        self.state = IDLE
        self.url = ''
        self.asks = False
        self.message = ''
        self.revision = 0
        self.process = None
        self.lock = threading.Lock()

    def changed(self, **values):
        for key, value in values.items():
            setattr(self, key, value)
        self.revision += 1

    def start(self, engine):
        """False when a login is already waiting or there is nothing to launch with."""
        with self.lock:
            if self.state == WAITING or self.launch is None:
                return False
            self.changed(engine=engine, state=WAITING, url='', asks=False,
                         message='로그인 창을 여는 중이에요…')
        try:
            process = self.launch(engine)
        except Exception as exc:
            self.changed(state=FAILED, message=f'로그인을 시작하지 못했어요. {exc}')
            return True
        self.process = process
        threading.Thread(target=self.pump, args=(process,), name='login-pump',
                         daemon=True).start()
        threading.Thread(target=self.watch, args=(process,), name='login-watch',
                         daemon=True).start()
        return True

    def pump(self, process):
        """Read what the CLI prints, in chunks: a 'paste the code:' prompt has no newline.

        The output is searched and dropped, never logged — the URL carries the OAuth
        state for this attempt, and it is nobody's business but the screen's.
        """
        seen = ''
        stream = process.stdout
        reader = getattr(stream, 'read1', None) or stream.read
        while True:
            try:
                chunk = reader(4096)
            except (OSError, ValueError):
                break
            if not chunk:
                break
            seen = (seen + chunk.decode('utf-8', 'replace'))[-8192:]
            url = self.url or find_url(seen)
            tail = clean(seen).split(url, 1)[-1] if url else ''
            asks = bool(url) and asks_code(tail)
            if url != self.url or asks != self.asks:
                self.changed(url=url, asks=asks, message=self.wait_text(url))

    @staticmethod
    def wait_text(url):
        if url:
            return '브라우저에서 로그인을 마쳐 주세요. 창이 안 열렸다면 아래 단추로 열 수 있어요.'
        return '로그인 창을 여는 중이에요…'

    def watch(self, process):
        deadline = time.monotonic() + self.timeout
        code = None
        while time.monotonic() < deadline:
            code = process.poll()
            if code is not None:
                break
            time.sleep(0.25)
        if code is None:
            self.kill(process)
            if self.process is process and self.state == WAITING:
                self.changed(state=FAILED, message='시간이 지나 로그인을 멈췄어요. 다시 눌러 주세요.')
            return
        if self.process is not process or self.state != WAITING:
            return              # cancelled, or superseded by a newer attempt
        if code == 0:
            self.changed(state=DONE, message='로그인 과정이 끝났어요. 연결을 확인하는 중이에요…')
        else:
            self.changed(state=FAILED, message='로그인이 끝나지 않았어요. 다시 눌러 주세요.')

    def send(self, code):
        """The code a browser showed, handed to the CLI that asked for it."""
        text = str(code or '').strip()
        process = self.process
        if not text or process is None or self.state != WAITING:
            return False
        try:
            process.stdin.write((text + '\n').encode('utf-8'))
            process.stdin.flush()
        except (OSError, ValueError, AttributeError):
            return False
        self.changed(message='코드를 보냈어요. 확인하는 중이에요…')
        return True

    def cancel(self):
        process = self.process
        if self.state != WAITING:
            return False
        self.changed(state=IDLE, message='로그인을 취소했어요.', url='', asks=False)
        self.kill(process)
        return True

    @staticmethod
    def kill(process):
        if process is None:
            return
        try:
            process.kill()
        except OSError:
            pass

    def settle(self):
        """Back to idle once a screen has looked at the result of a finished attempt."""
        if self.state in (DONE, FAILED):
            self.changed(state=IDLE)

    def view(self):
        return {'engine': self.engine, 'state': self.state, 'url': self.url,
                'asks': self.asks, 'message': self.message, 'revision': self.revision}

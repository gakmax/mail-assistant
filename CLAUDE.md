# CLAUDE.md

Windows-only tkinter app with a second, web-based set of screens. Polls a POP3 mailbox (Hiworks is only the default host), sends each mail to the
Codex CLI or Claude Code (`config['engine']`) for analysis, stores everything in sqlite, and writes the result into a
desktop Excel workbook over COM. The window (`app.py`) reads from the database,
not from the workbook: 현황·메일·일정·실행·설정 tabs over `mail.db` — those are the
tkinter fallback's own tab names, and the web screens call the same first page
대시보드. The same database also backs the NiceGUI screens in `webui.py`, opened with
`MailAssistantTools.exe web` — ten pages on 127.0.0.1, sharing one `Hub`. Shipped as
an unsigned Inno Setup installer built by GitHub Actions, with in-app updates from
public GitHub Releases.

User-facing behaviour, install steps and troubleshooting live in `README.md` —
read it before changing anything the user sees. This file is only the things
that break silently if you don't know them.

## Commands

```bash
python -m unittest discover -s tests -v    # from the repo root; 1023 tests, all platforms
```

```powershell
.\packaging\build.ps1                      # Windows + Inno Setup 6: exe and installer
.\packaging\shoot.ps1 -Source -Path /mail  # headless screenshot of one web page
.\packaging\spike.ps1 -Venv                # bundle size and cold start, web only
```

The web screens run off Windows too, which is how they are developed:
`PYTHONPATH=. python packaging/entry_web.py --browser`.

Release: bump `__version__`, commit, `git tag -a vX.Y.Z -m "..."`, push the tag.
CI does the rest.

## Invariants

**The version lives in exactly one place** — `mail_assistant/__init__.py`. The
installer's `AppVersion`, the exe version resource, the release asset name and
the update comparison all derive from it. CI fails the build if the tag and
`__version__` disagree.

**Release tags must be annotated.** `git push --follow-tags` skips lightweight
tags, so `git tag vX.Y.Z` pushes nothing and no release is built. Use
`git tag -a`.

**Never commit a webhook or any secret.** `report.DEFAULT_WEBHOOK` is `''` in
source; CI writes `mail_assistant/_secrets.py` from the `DISCORD_WEBHOOK`
repository secret. The repo is public and secret scanning will revoke a pushed
Discord URL. A source checkout reports nowhere, which is correct.

**`latest.json` is a frozen filename.** The updater reads
`releases/latest/download/latest.json`, a redirect that resolves by exact asset
name. Renaming it strands every installed copy. The installer's own filename is
versioned and free to change.

**`AppId` in `installer.iss` must never change.** It is the identity Windows
uses to recognise an upgrade; a new GUID installs side by side instead.

**Close the mutex before launching the installer.** `main()`'s `finally` calls
`win32api.CloseHandle(mutex)` and *then* `update.launch(...)`. Reversed, Setup's
`AppMutex` check collides and, under `/SUPPRESSMSGBOXES`, fails as exit code 2 —
"user cancelled" — with no visible error.

**'새 버전이 없습니다' and '물어보지 못했습니다' are different sentences.**
`update.check()` returns None for both, so `Updater.recheck()` tells them apart by
whether `update_checked` moved: `remember()` writes that stamp only after the manifest
was really fetched. A 지금 확인 that silently claimed 최신 버전입니다 behind a proxy
that ate the request is exactly the failure this replaces — the old 설정 화면 said
'건너뛴 버전이 없습니다', which answered a question nobody asked. `recheck()` also
copies the stamp back into the live `config` dict, because `remember()` only touches
the file and 마지막 확인 reads the dict.

**Settings saves must merge.** `App.save_settings()` writes
`{**config, **updated}`. The form holds seven fields; `webhook`, `update`,
`update_skip` and `update_checked` are not among them and a plain write deletes
them. `update.remember()` exists for the same reason and is the only thing that
should touch `config.json` from outside the GUI.

**The Codex model list is read, never shipped.** `settings.read_models()` parses
`%USERPROFILE%\.codex\models_cache.json` — the file the CLI itself writes on every
run — and offers only the entries marked `visibility: list`. Hardcoding slugs was
tried and thrown away: the ones a ChatGPT account may use turn over every few weeks
(every `gpt-5.1-codex*` name was already refused by the API by the time the picker was
written), and a stale default fails *every* analysis with nothing on screen to explain
it. So a missing cache offers 기본값 alone, `model_rows()` keeps a row for whatever is
saved even after Codex stops listing it, and `field_errors` still rejects a model with a
space in it because the value becomes one `--model` argument.

**직접 입력 is gone, and 성능·사용량 are a position in Codex's own order.** The free-text
box was the developer's answer to a list that might be missing something, and what it
actually shipped was a box that took any word at all — a name Codex has retired fails
every analysis, quietly, which is the exact failure the cache is read to avoid. What
replaced it is one `ui.select` (a ttk `Combobox`, `state='readonly'`, in the fallback)
whose rows read 'GPT-5.6-Luna · 가볍고 빠름 · 사용량 적음', because the person choosing
here reads mail for a living and has no reason to know what a slug costs. The cache
carries no price and no speed field; it carries `priority`, the order Codex lists them
in, so `model_choices()` sorts by it and `model_traits(index, total)` turns a row's
*place* into the two words — relative, never absolute, whatever is on offer this week.
`GRADE_NOTE` says that out loud under the dropdown rather than letting the words read as
Codex's own answer, a model Codex has stopped listing carries no words at all, and
`webui.COST_TONES` colours only the 사용량 half (a test holds it against `GRADES`) for
the reason 분석 결과 spends its accent on two blocks of four.

**Codex 사용량 comes from the app-server, and it is the one Codex call outside the
slot.** The CLI knows what is left of the account's quota and `codex exec` is the one
place it will not say so: `--ephemeral` writes no rollout (which is the point — a
rollout would put mail bodies on disk under `~/.codex/sessions`), and the exec `--json`
stream carries token counts and no rate limits. So `services.codex_usage()` opens one
short-lived `codex app-server` over stdio, sends `initialize` and
`account/rateLimits/read`, and kills it in a `finally` — a server left running is one
orphan per beat. Three things follow. It does **not** take `codex_slot()`: that
semaphore exists because analysis, 상담 and the briefing share one quota, and this is
the only call that spends none — while also being the thing a reader most wants while a
240-second analysis holds the slot. It is read on `USAGE_SECONDS`, not on the shell's
five-second beat, and `Meter`'s own gate and lock are what keep ten open pages to one
process between them. And a quota nobody has managed to read draws **nothing** — not
0%, not '?' — which is `badge_text()`'s rule for a zero and `recheck()`'s for a check
that never reached GitHub. `usage.snapshot()` reads 'out of messages' from the
backend's own `rateLimitReachedType`/`ordinaryUsageAllowed` and never off 100%: a
percentage is a measurement and the permission is an answer.

**광고·뉴스레터는 Codex를 한 번도 부르지 않고 내려놓고, 그 판단은 헤더가 한다.**
`rules.py` 가 따로 있는 이유가 곧 이 규칙이 category 를 보지 않는 이유다: `category`
(공지)는 분석이 *만드는* 값이라, '공지면 건너뛴다'는 이미 값을 치른 뒤에야 할 수 있는
말이다. 분석 전에 아는 것은 헤더와 본문뿐이고, 그래서 보는 것도 그것뿐이다 —
`List-Unsubscribe`·`List-Id`·`Precedence: bulk|junk|list`·`Auto-Submitted`, 그리고
정보통신망법이 제목에 요구하는 `[광고]` 표기. 낱말 짐작이 아니라 **보낸 쪽이 스스로
밝힌 사실**이라는 점이 이 신호들의 값이고, 그래서 `parse_mail()` 이 그 네 헤더를 같이
들고 나온다(`raw` 를 보관하므로 마이그레이션은 없다).

**거르는 것은 광고와 뉴스레터이지 공지가 아니다.** `10월 정기 점검 일정 안내` 와
`단가 인상 안내의 건` 은 둘 다 공지이고 둘 다 마감과 우선순위를 달고 나온다 — 이 앱이
있는 이유에 가까운 메일들이다. 같은 계산에서 `own_domain` 가드가 나온다: 사내 그룹웨어·
인사 공지가 수신거부 헤더를 다는 일이 실제로 있고, 그때 걸러 버리면 놓치면 안 되는 바로
그 메일을 놓친다. 오탐 하나가 정탐 백 개보다 비싸다. 그 가드는 `endswith` 하나로는 안
된다 — `evil-monitorapp.com` 이 `monitorapp.com` 으로 통과하므로 정확히 같거나
`'.' + own` 으로 끝나야 한다.

**그리고 건너뜀은 삭제가 아니다 — 제 상태를 갖는다.** 조용히 사라지는 필터가 이 프로젝트
가 가장 싫어하는 실패라, 건너뛴 메일은 목록에 남고 사유를 말하고 다시 분석이 되돌린다
(`reset()` 이 `skipped` 도 비운다). 상태가 새로 필요한 이유는 갈 곳이 없어서다: `분석
대기`(`attempts = 0`)로 두면 영원히 차례를 기다리는 것처럼 보이고, `실패`로 세면
`overview.failures()` 가 `attempts` 로 세므로 **시도하지도 않은 메일이 분석 실패 카드를
부풀린다**. 그래서 `SKIPPED` 는 `STATES`·`STATE_SQL` 의 한 값이고, `분석 대기` 의 SQL 에
`AND skipped = ''` 가 붙는다. `Store.skip()` 은 `retry_at` 을 `NO_RETRY` 로 미는데 그것은
`Unanalyzable` 이 이미 쓰는 길이고, `attempts` 는 건드리지 않는다.

**`LIST_COLUMNS` 에 빠진 컬럼은 `state_of()` 에서 조용히 없는 것이 된다.** `skipped` 가
그 자리를 한 번 겪었다: DB 에는 사유가 있고 `STATE_SQL` 의 필터도 맞는데 목록만 '분석
대기' 라고 말했고, 그 사이에도 테스트는 통과하고 있었다 — `detail()` 은 `SELECT *` 라
상태가 맞았기 때문이다. `state_of()` 가 `'skipped' in row.keys()` 로 참아 주는 만큼 조용
하다. 목록이 그리는 값을 하나 늘리면 `LIST_COLUMNS` 를 같이 보고, 테스트는 `detail()` 이
아니라 **`page()`/`search()` 가 돌려준 줄로** 상태를 확인해야 한다.

**'이 계정으로 몇 통'은 재는 것이지 표에서 읽는 것이 아니다.** OpenAI 는 Free·Go 의
Codex 한도를 숫자로 내놓지 않는다 — Plus 이상만 표에 있고, 무료는 '둘러보는 용도'라고만
적혀 있다. 그래서 `usage.capacity()` 는 계정이 스스로 말하는 사용률을 이 앱이 그 창에서
분석한 통 수로 나눈다. 요금제가 무엇이든 맞는 값이고, 남이 발표해 주기를 기다릴 필요가
없다는 것이 이 계산의 전부다. 분모는 새 자료가 아니라 `analyzed_at` 을 세는
`Store.analyzed_count()` 이고, 구간은 `window_since()`(= `resets` − 창 길이)다.

넷이 붙어 있다. **5시간 창으로만 잰다** — 주간 창은 며칠에 걸쳐 차므로 '지금 속도'가
아니다(`worst()` 가 칩에 주간을 그리더라도 추정은 primary 를 본다). **`MIN_PERCENT`(5%)
아래에서는 아무 말도 하지 않는다**: `as_percent()` 가 정수로 반올림하므로 4%에서 1통이면
답은 25통이 아니라 반올림이고, 30통이라고 들었다가 12통에서 멈추는 것보다 아직 모른다고
듣는 편이 낫다 — `badge_text()` 의 0과 `recheck()` 의 '물어보지 못했다'가 이미 따르는
규칙이다. **틀리는 방향이 안전한 쪽이다**: 브리핑·초안·번역·상담도 같은 한도를 쓰면서 이
통 수에는 잡히지 않으므로 통당 값이 비싸게, 남은 통 수가 적게 나온다. 그리고 **추정 줄만
tooltip 을 단다** — 나머지 줄은 계정이 말한 값이고, 어느 쪽인지 말하지 않으면 읽는 사람이
둘을 같은 무게로 읽는다. `analysed` 를 넘기지 않은 화면(헤더 칩)은 그 줄을 아예 그리지
않으므로, 이 값은 물어본 화면에만 나온다.

**메일을 확인만 하는 동안에는 모델 비용이 들지 않는다.** 한도를 쓰는 것은
`services.codex_json()` 을 지나는 다섯(분석·상담·브리핑·초안·번역)뿐이다. POP3 수집은
Codex 를 만나지 않고, `check_login()` 은 `codex login status` 라 슬롯만 잡고 모델을 부르지
않으며, `codex_usage()` 는 그 자체가 '한도를 쓰지 않는 유일한 호출'이라 슬롯도 잡지 않는다.
그래서 **확인 간격이 비용을 정하는 방식은 간접적이다**: 간격이 짧으면 `group_mails()` 가
덜 찬 묶음을 자주 보내고, `codex exec` 는 본문 한 글자 전에 약 15,500 토큰을 고정으로 먹으
므로(그리고 `--ephemeral` 때문에 `cached_input_tokens` 는 늘 0이므로) 같은 메일 수가 더
많은 호출로 쪼개진다. 한도가 좁은 요금제에서 간격을 늘리라는 조언의 근거는 폴링이 아니라
이 묶음 효율이다.

**'분석 중' is a column on the mail, not a log line.** `Store.mark_analyzing()` writes
`analyzing` before the Codex call and the worker's `finally` clears it — every
path, including the one that gives up, or a mail reads 분석 중 for ever and
`Store.reset()` then refuses to touch it. A crash cannot run that `finally`, so
`worker.run()` clears the marker at every start. One call at a time (`codex_slot` is a
`BoundedSemaphore(1)`), but that one call now reads a **batch**, so `mark_analyzing()`
takes a list and every row in the group carries the marker until the answer comes back;
`analyzing()` returns the first of them and no screen reads it. `state_of()` puts it *before* 실패: '2회 실패' of a mail Codex is reading right now
is a week-old fact. `reset()` skips a marked row and returns how many it changed —
clearing a result whose answer is already on its way would be overwritten, so a
button that said '요청했습니다' would be describing something that did not happen;
`reanalyze_text()` is that count turned into a sentence.

**'다시 분석' is a booking, not the analysis.** It clears the result and calls
`Hub.wake()`; the analysis is the worker's, exactly as collecting is. With 수집
stopped there is no worker to wake, and the screen said '요청했습니다' and nothing ever
moved — the same silence `collect_text()` exists to break, which is why
`reanalyze_text(asked, wanted, running)` adds the same kind of sentence rather than
the button being disabled: a request made before 시작 is real and keeps. `REANALYZE_TIP`
says the dependency unconditionally, because the tooltip is built once and the worker
can start or stop underneath it.

**One list of filter values, in `core.STATES`.** The dropdown in `app.py`, the one
in `webui.py` and the SQL in `core.STATE_SQL` are the same set; a value offered with
no SQL behind it would quietly list everything, so a test holds them equal. `handled`
now carries three values — `''`, `PROGRESS`, `HANDLED` — because the kanban's middle
column *is* the mail's own state rather than a second place to keep it.

**A `<<TreeviewSelect>>` handler must never re-set the selection.** ttk queues the
event for every `selection set`, whether or not the selection actually changed
(`SELECTION_SET` in `ttkTreeview.c` flags a change unconditionally), so a handler
that calls `selection_set` again feeds the event straight back and the window
spins on its own events until Windows marks it 응답 없음. `App.select()`,
`show_mail()` and `paint_list()` each compare against the current selection
before setting it.

**The draft box is the only user-owned text in the window.** `poll()` reopens the
selected mail on every worker report, so `show_mail()` must not refill the draft
while an edit is in progress: it compares the widget against `draft_baseline`
and leaves a dirty draft alone. `flush_draft()` saves it before anything can
replace it — switching mail, `close()`, and the teardown in `poll()` all call it.
Reloading unconditionally silently discarded whatever the user had typed in the
seconds before a poll.

**A credential read that fails is not a credential that is missing.**
`services.read_password()` raises `LookupError` only for winerror 1168; anything
else propagates, and `App.stored_password()` puts it in `self.password_error` so
the lamp reads 확인 실패 instead of 없음. Swallowing it told the user to re-enter
a password that was already stored. `save_settings()` reads the password back
after writing it for the same reason.

**`win32timezone` is imported by pywin32's C code, and only the frozen build
notices.** Any Win32 call that returns a time builds its tzinfo by importing that
module from C, and `CredRead`'s `LastWritten` is one — so `read_password()` raises
`ModuleNotFoundError: No module named 'win32timezone'` in a bundle that did not list
it, which is every poll and every 비밀번호 저장. No static analysis can see the import;
it is in the spec's `HIDDEN` for that reason alone. `selftest` used to read
`win32cred.CRED_TYPE_GENERIC` — a constant, which proved only that the .pyd loaded —
and so passed while the app could not read a password at all. `check_cred()` now
writes, reads back and deletes a throwaway credential instead. A probe that only
imports a module is not a probe of what the app does with it.

**A `.ps1` carrying Korean text needs a UTF-8 BOM.** Windows PowerShell 5.1 reads
a BOM-less script as the ANSI codepage — 949 on a Korean box — and CP949 is
double-byte, so an odd-length run of non-ASCII bytes pairs its last byte with the
character that follows. When that character is the closing quote, the string never
ends and the parser reports a cascade of errors on unrelated lines. `installer.iss`
already carries a BOM for the same reason; `build.ps1` survived only because every
non-ASCII run beside a quote happened to be an even number of bytes. Both now have
one. `[System.Management.Automation.Language.Parser]::ParseFile` checks a script
without running it.

**`webui.py` must keep importing without nicegui.** The shaping helpers sit at
module level and every `from nicegui import ui` is inside the function that needs
it. That is what lets `tests/test_webui.py` cover the screens on Linux — the first
UI coverage this project has ever had, and the reason to keep the split.

**nicegui is the one declared exception to stdlib-only**, recorded in
`requirements.txt` and priced in `UI-PLAN.md` 6절: the bundle went from 37.9MB to
59.6MB; ECharts adds ~1.8MB and Pretendard 2.06MB on top (the CI build prints the
real number).
Two things hold that number down and both are easy to lose:

* `Analysis.datas` must be filtered *after* the hook runs. hooks-contrib ships
  `hook-nicegui.py` with a bare `collect_data_files('nicegui')`, so vendored
  JavaScript dropped in a spec-level `collect_all` is added straight back. The
  filter drops ~19MB of element bundles this app never creates. **`echart` is the
  one deliberate exception** and must stay out of `DROP_ASSETS` in both specs: every
  chart in `webui.py` is a `ui.echart`, so its 1.8MB ships. `selftest`'s
  `check_echart` fails the CI build if a spec change drops it again.
* `pywebview` used to be excluded for exactly one reason — `requirements.txt` did not
  install it — and that reason was circular, so 0.4.0 put it in requirements instead.
  **`MailAssistant.exe` is now the screens in a pywebview frame**, which makes
  `webview`, `pythonnet` and `clr_loader` load-bearing. It costs 4.3MB because on
  Windows pywebview drives WebView2, the Edge engine already on the machine, rather
  than embedding a browser the way Electron does.

**The browser fetches third-party assets from `/vendor`, never a CDN.** FullCalendar
(MIT, standard views only) and Pretendard (OFL-1.1, one 2.06MB variable woff2) are
vendored in `mail_assistant/vendor/` because this app has to work offline and behind
a proxy, where a CDN reference leaves a blank page and no error. `webui.vendor_path()`
locates them either side of freezing, the spec copies the folder whole, and
`selftest`'s `check_webui` is what notices when one did not arrive. The font's
`@font-face` lives in `THEME` and **`FONT_PRELOAD` must stay in the head**: ECharts
paints its labels into a canvas once and never repaints when a font lands late, so a
merely-declared font gives you charts in 맑은 고딕 and a page in Pretendard. Two grid
paddings exist for the same font — `AXIS_GUTTER`, and `trend_option`'s `left` — because
`containLabel` sizes the axis gutter from ECharts' own guess at label height, which
Pretendard's taller line box overruns.

**Screen styling lives in `webui.THEME`, not in `.style()` calls.** One `<style>`
block, injected once by `shell()`, holds the tokens (`--ink`, `--card`, `--brand`, …)
and the component classes (`.ma-card`, `.ma-kpi`, `.ma-tag`, `.ma-table`, `.ma-lane`,
`.ma-chat`). A page reaches for `.classes()` first and `.style()` only for a value
that is genuinely per-element — a width, a computed tone. The colours themselves still
come from `style.py` through `css_color()`, so the window and the pages cannot drift
apart. Two of those rules exist because nicegui's own defaults fight the page:
`.nicegui-content` is a flex column with `align-items:start`, which shrink-wraps the
header band and stops a long log line wrapping, and every surface that stacks text
(`.ma-card`, `.ma-sunken`, `.ma-note`) therefore declares `display:block`.

**The ladders are TDS's, and `toss_design.md` is what they answer to.** Radius, type,
colour, shadow and motion are all tokens, and none of the values are ours: the file in
the repo root is the system these screens are built on. That matters most where it is
tempting to re-decide — radius went from a ladder of five we invented (6/8/10/12/999)
to TDS's nine (4/8/12/14/16/20/24/32/999), and the reason is not that nine is better
than five. It is that the ladder is no longer ours to choose. TDS puts a badge at 6 and
an S button at 10, off its own ladder, so those arrive as `--r-badge` and `--r-btn-s`:
a value off the ladder has to be *named* or it is back to being a stray number.

Type is the same finding where it costs reading rather than looking. Seventeen sizes
were in use — 9.5 through 25, with 11 and 11.5 and 12 all present and nothing saying
which was which. `--fs-h1/-h3/-h4/-t1/-t2/-b2/-b3/-cap/-caps` are TDS's ramp; `--ic-s/-m/-l`
is a *separate* ladder, because a 19px icon is not 'one step larger than body text'.
Where TDS's own step is a phone's and this is a 1440px desktop, the ramp is still what
gets picked from — the doc says a desktop surface designs its own hierarchy rather than
carrying the mobile one across, so a card title is `label-m` (15/600) and not
`title-1` (18/600), and it is still a named step.

Shadow is four rungs (`--shadow-1/-2/-3/-toast`), all navy-900 at a low alpha, and flat
is the default: a shadow appears on a floating surface and nowhere else. **`box-shadow:inset`
is not available** — TDS's pressed state is the `--press` overlay, not an inner shadow —
which is why the 메모 drop indicator is a bar in the grid gap rather than a rule inside
the card. Motion is `--dur-fast/-base/-slow` (.12/.2/.32) with `--ease` and `--ease-out`,
and this file had already arrived at those numbers on its own before TDS was applied.
`--stagger` (.03s) is not a fourth rung: nothing lasts that long, it is the beat between
two rows arriving together.

Three things stay off the ladders and a test names each: circles (`50%`); anything whose
radius is really its own height — bar fills, drop indicators, scrollbar thumbs all take
`--r-full`; and the two ambient loops (`ma-beat` 1.7s, `ma-beam` 5s), which are background
rather than interaction. A test fails on any `border-radius`, `font-size`, `box-shadow` or
`transition` in `THEME` that carries its own number.

**A page names a colour as a token, never as a hex, and the theme is the browser's.**
밝게·어둡게 and four 포인트 색 are classes on `<html>` (`ma-dark`, `data-accent`) that
`theme.THEME_BOOT` sets from localStorage in the head — the sidebar fold's rule, and for its
reason: the server has nothing to do with how dark somebody likes a window, and a class set
before Vue mounts is what stops a dark page flashing white. So every colour constant in
`webui.py` (`INK`, `BRAND`, `STATUS`, `TREND_TONES`, `NOTE_COLORS`…) is a `var(--…)` string,
and `webui.css_color()` is a wrapper that turns a style.py role into its token
(`ROLE_TOKENS`) — calling `style.css_color` there would freeze that spot in the light theme.
`theme.py` holds every value: `LIGHT` is style.py's palette verbatim (a test holds light blue
to it, so nobody who never opens 화면 sees a pixel move), `DARK`, `ACCENTS`, `NOTE_PAPER` and
the shadows, and `palette()`/`resolve()` answer any token for any theme, which is how tests
measure contrast. Four places cannot take a token and each has its answer. **A canvas**:
ECharts paints `var(--x)` as nothing, so `chart()` and the 대시보드's in-place repaint pass the
option through `chart_colors()`, which turns each token into nicegui's dynamic `:key` →
`maPaint('var(--x)')`, resolved in the browser on every setOption — option builders stay
pure and keep returning tokens. **An alpha**: `'{color}1a'` cannot append to a token, so
washes are `wash()` → `color-mix(in srgb, … N%, transparent)`. **Quasar's own surfaces**:
`Quasar.Dark.set()` is called once the app exists, `ui.colors(dark=CARD, dark_page=BG)` and
the `html.ma-dark .q-*` rules point its near-black cards and white text back at the tokens.
**The toast and tooltips** stand on `--inverse`, never `--ink` — ink is the light colour in the
dark theme. Status hues (`urgent`/`soon`/`ok`) are lifted in the dark rather than reused,
because TDS green-500 is 1.6:1 on a dark card, and they never follow the accent: they mean
something. `test_theme.py` fails on a `var(--x)` no theme defines and on a hex left in a THEME
rule. The workbook and the tkinter fallback never see any of this.

**Light colour still comes from `style.py`, and that is what keeps the workbook in step.** The
TDS palette is carried across to sRGB there, once, with the OKLCH it came from written
beside each value; `css_color()` is how a screen reads it. `DASH_*` deliberately does not
follow — those are the dark 대시보드 sheet's, and TDS green-500 is a deep green that would
vanish on a black card. `toss_design.md` says out loud that its own colour tokens are
reconstructions rather than a published table, so if a value turns out to be wrong there
is exactly one place to fix it — and one of them was. The brand blues are the **rendered**
values (`#3182F6` / `#1B64DA` / `#E8F3FF`), not the doc's OKLCH: carried across to sRGB
that gives `#2887EE`, which is lighter and further toward cyan than the blue the product
actually draws. Those three are the exception and they say so in `style.py`; everything
else still comes from the doc.

**A toast's surface never changes; its icon is what says whether it worked.** It is
TDS's toast: a `fill-primary` (grey-900) surface at `--r-l` with `--shadow-toast`, and a
20px green circle carrying a white check. All 79 `ui.notify` calls were typed `None` — `'설정을 저장했어요'` and `'저장하지 못했어요'`
arrived as the same grey box, and the reader had to finish the sentence to learn which
one it was. `toast(message, mark=…)` is the only caller now and `TOAST_MARKS` has
exactly three: `done`, `fail`, and `wait` for a booking whose answer comes later —
which this app has more of than either of the others, because 다시 분석, 브리핑 and
초안 are all handed to the worker. Quasar's own `type=` is deliberately not used: it
paints the whole surface green or red, and a toast here lands over the list or the
draft somebody is reading, where that block of colour is bigger than anything under
it. The surface stays the slate the hover cards and chart tooltips already use. It is
`toast()` and not `say()` because `update_panel` has a local `say(text)` of its own,
which is the same trap `note_tally()` is named around.

**A keyboard has somewhere to be, and pressed is an overlay.** There was no focus rule
at all — not one `:focus-visible`, not one `outline` — so what a Tab press looked like
was whatever Quasar gave, in Quasar's blue, decided by nobody. It is `:focus-visible`
rather than `:focus` so a mouse press does not leave a ring on what it just pressed,
and it is `outline` rather than `box-shadow` so it survives `overflow:hidden` and moves
nothing. Pressed is `--press` painted as a background *image* over the fill the surface
already has: `.q-btn:before` is Quasar's own elevation shadow and `.q-focus-helper` is
its hover machinery, so neither is available, and a background layer needs neither.
Disabled dims the whole node with `--disabled` instead of repainting its ground — a
button that goes grey underneath and keeps its label has stopped looking like the button
it still is. `shoot.ps1` cannot press a key, so none of this is visible to any test this
project can run; the tests hold the rules, not the rendering.

**Tabular figures are for columns, and prose is not a column.** `body` carried
`font-variant-numeric:tabular-nums`, which is a table setting applied to the whole site:
'미처리 11건' in a briefing sentence had its 1s padded out to the width of a 0, and every
count in a summary, a memo or a log line read with a hole in it. The default is
`proportional-nums` now and five places ask for tabular by name — the list, the 원문
sheet, the KPI figure, the log and the money rows. A test holds `body` to proportional,
because the cheapest way for this to come back is one line in a reset.

**Brand fill is for the button that commits; a diagnostic is not one.** The rule is one
brand button per surface, and a settings page made of independent form cards honestly
has one per card — two 저장 and 비밀번호 저장 each commit their own card and all three
keep it. What was wrong was 메일 연결 점검 wearing brand while Codex 상태 점검 beside it
was outline: two buttons that do the same kind of thing, drawn at two weights, on the
one screen where the difference matters. `run_page` already had this right (시작 brand,
중지 outline, the rest flat) and is the shape to copy.

**Screen copy is 해요체; the Codex prompts are not.** 206 sentences were 격식체 and 47
were bare imperatives (`~하세요`). The app's whole position — reading mail on somebody's
behalf and telling them what it found — is the one 해요체 is for, and the rule arrives
with a second one worth as much: an error moves the reader on rather than stopping them,
so `'설정을 먼저 저장하세요'` became `'아직 설정이 비어 있어요. 설정 화면에서 메일
주소부터 저장해 주세요'`. `collect_text()`, `reanalyze_text()` and `briefing_text()`
were already doing exactly this; they just had no name for it. Three things are outside
the rule and `tests/test_copy.py` names each: **`services.py`'s prompts**, where
`~하세요` is an instruction to a model and changing the tone changes what is being asked;
docstrings and comments, which developers read; and a developer-only exception like
`core.py`'s `SQL 리터럴에 쓸 수 없는 값입니다`, which is a programming error and not a
situation a user can act on. `~해 주세요` and `~마세요` are 해요체 and stay — what the
test rejects is the bare imperative, because the Don't being followed is about
directive *labels*, not about asking politely.

**The destinations live in `PAGES`; `NAV_GROUPS` holds nothing but paths.**
`nav_rows()` takes the name and icon from the first and the order and grouping from the
second, so a page added to `PAGES` and forgotten in `NAV_GROUPS` is reachable by URL and
by nothing on screen — a test holds the two sets equal, the way `core.STATES` is held
against `STATE_SQL`. They were one horizontal list in the header band until 0.6.0, with
`overflow-x:auto` and `scrollbar-width:none`: nine Korean labels already spent ~670px of
a 1240px band, so anything else put beside them pushed 설정 off the end with no scrollbar
and nothing on screen saying so. That is the arithmetic the sidebar exists for, not
taste.

**A sidebar badge is `nav_counts()`, never a `COUNT(*)`.** It calls `overview()` and
`board_counts()` — the same functions the 대시보드 cards and the kanban tally read — so
the number beside 메일 and the card called 미처리 메일 cannot disagree, and a mail whose
analysis produced no `next_action` is not counted as a 할 일 card by either. `badge_text()`
draws nothing for a zero, for the reason the 분석 실패 card is absent rather than 0.

**Collapsing the sidebar is CSS and localStorage; the server never hears about it.**
`rail_css()` holds the rail's rules once and `THEME` emits them twice — under
`html.ma-rail`, which the ≡ button writes, and inside the `SIDE_BREAK` media query under
`html:not(.ma-wide)`, which is the breakpoint's own answer when nobody has chosen. Three
states and not two: with only a rail class a narrow window could never be opened out
again, and the button would do nothing exactly where the labels are hardest to spare.
`RAIL_TOGGLE` is a `js_handler` for the same reason `dragover` is one — a class name is
not worth a websocket round trip — and `RAIL_BOOT` re-applies the choice from the *head*,
before Vue mounts, or a sidebar left collapsed opens and shuts on every page load. The
rail keeps the badge's **number**: '아이콘만' was never 'and no count', which is what the
8px dot it used to draw amounted to. The name the hidden `.ma-side__label` takes away
comes back as `::after` on the row's own `data-name` — the page's own tooltip, as on the
calendar, rather than a native `title` — and that one line is why `.ma-side` turns
`overflow:visible` in the rail.

**Nothing in `rail_css()` may be `display:none`, and the badge is absolute in both
widths.** The fold is one gesture and the sidebar animates its `width`, so every rule
the rail changes has to be a value the wide sidebar can travel *to*: the labels
collapse by `max-width:0` rather than vanishing on the first frame; the icons are
centred by `padding-left` rather than `justify-content`, which cannot be animated to
and so jumped the icon to the middle of a still-wide row; `.ma-side__group` carries a
pinned `SIDE_GROUP` height because no height animates from `auto`, and rolls up into
its own `border-top` rather than swapping a background; and `.ma-badge` is
`position:absolute` in the wide sidebar too, because a box that is in the row's flow
one frame and on the icon's shoulder the next teleports 150px left while the sidebar
it belongs to is still moving. One curve and one duration for all of it (`SIDE_EASE`),
or it reads as several things happening rather than one. A test holds each of those.

**원문's 복사 copies what is on screen, and `turn()` is what keeps it honest.**
One button for both readings rather than one each: 복사 can only mean the panel that is
showing. Switching readings is a visibility swap with no rebuild, so the tooltip is
moved by `set_text()` inside `turn()` — an element method, which needs no client — and
what goes on the clipboard is the text as it was written, never `body_panel()`'s HTML,
for the reason 상담's 답변 복사 copies `text` and not `rich_text(text)`.

**`.ma-chatwrap` is sized to the frame, and `CHAT_CHROME` is that arithmetic.**
The thread was `min(58vh, 470px)` and stopped ~200px short of the bottom of a window
that opens at `WINDOW`. It is `calc(100vh - CHAT_CHROME)` now — the header band (56px
and its hairline) plus `.ma-page`'s own 20px/56px padding, measured off the real frame
— with `.ma-thread` a flex column and `.ma-chat` the one thing in it that grows. Below
the 900px breakpoint the two cards stack and the height goes back to a number, because
stacked they are taller than any window. Change `.ma-page`'s padding and this constant
is what goes stale; a test holds the two together.

**The 대시보드's 수집 기록 is shut, and its state lives outside the refreshable.**
`run_block` is rebuilt on every `REFRESH_SECONDS` beat, so the open/shut choice cannot
live in `run_strip()` — `home()` owns the dict and hands it in, exactly as `window`
owns the 마감 toggle. The fold itself is `grid-template-rows:0fr → 1fr` and a class
swap in the handler, never a `refresh()`: a height cannot animate from `auto`, and the
rebuild is what the animation would be thrown away by. The chevron is absent when
there is no message and no log, for the reason an empty badge draws nothing.

**The fold button lives on the sidebar, and in the rail it is the mark's own square.**
It sat in the header band until 0.8.2, which put the control a page away from the thing
it moves and spent band width on navigation. `.ma-side__top` holds the brand link and
the button; in the rail there is one square at the top and both want it, so the button
is absolutely positioned over the mark and `.ma-side__top:hover` swaps their opacity —
the collapsed sidebar's only press has to be a press, not a 12px corner. The rotate rule
followed the class, so `rail_css()` names `.ma-side__fold` and a test holds the header
band's old class out of `THEME`. Its tooltip is anchored `center right` by hand rather
than left to Quasar's default, which drops it onto the first nav row the fold just hid.

**`.ma-main` is a block, never a flex column.** `.ma-page` centres itself with
`margin:0 auto`, and an auto cross-axis margin on a *flex item* beats `align-self:stretch`
— the page then shrink-wraps to its content, which on the 대시보드 wrapped the four KPI
cards 3+1 and left a 220px gutter down both sides. Nothing errors and no test sees it;
it simply looks like a window someone forgot to fill. `min-width:0` on the same rule is
the other half: a flex child's default minimum is its content, so without it the 메일
table pushes the sidebar off the screen instead of scrolling.

**`shell()` repaints; it never rebuilds.** One `chrome()` call per `REFRESH_SECONDS` beat
feeds the badges, the 수집 중 chip and the 새 버전 pill together, and the tick then uses
`set_text`/`style`/`classes` only — every page in the app is drawn inside this shell, so a
`@ui.refreshable` here would take the 메일 목록's ticked checkboxes, the search box being
typed into and the open dialog with it. The counts are re-read only when `Hub.revision`
moves *or* the cache is older than one beat, because the worker collects without touching
that integer; and `home()`'s `read()` calls `note_counts()` with the rows it has already
fetched, so the 대시보드 does not read the whole mailbox twice on the same tick.

**A `q-table` cell slot is coloured by an expression, never by a JSON blob.**
`tag_cell()` builds the `:style` lookup with single quotes throughout, because the
whole expression sits inside a double-quoted Vue attribute and `json.dumps` would
close it on the first key. `'3회 실패'` carries its count, so the 실패 tone is matched
with `props.value.includes('실패')` rather than a table key. There is no longer a mark
for the open row: the mail opens in a dialog over the list, and a highlight that only
moves when the table is rebuilt pointed at the wrong row more often than the right one.

**A mail's hover card is `mail_tip()`, and it rides on the row.** One shape for the
브리핑's 먼저 볼 메일 and for the 메일 목록's own ⓘ button, so the same mail cannot
describe itself two ways on one screen. It is built in `listing()` from the row the
list already fetched — `Store.LIST_COLUMNS` carries `result`, so there is no second
query — and the q-table slot reads `props.row.tip.*` in the browser: a hover that asked
the server would be a round trip per pointer. Two consequences. Its `summary` and
`action` are in `list_signature()`, because a re-analysis can rewrite them while
우선순위 and 상태 stay where they were, and a repaint is the only thing that refreshes
a tooltip drawn from a row. And the `ⓘ` carries `@click.stop`, for the reason
`body-selection` does: Quasar lets a cell's click reach the row, which opens the mail.

**The 메일 list is sorted by its own header, and that costs three slots.** The page is
sorted and paged in sqlite, so q-table's own `sortable` would only reorder the fifty
rows it is holding; `header_cell()` emits instead, and `$parent.$emit` is the *only*
route a slot template has back to the server — `$parent` is the q-table, whose vnode
props carry the `onSortby` that `table.on('sortby', …)` registered. Two things a
custom header cell must not forget: `:style="props.col.headerStyle"`, because q-table
stops applying the column widths the moment the cell is yours, and that the argument
arrives as the client's *list*, which is what `clicked_key()` unwraps. The third slot
is `body-selection`: Quasar's own checkbox lets the click reach the row, so without
`@click.stop` ticking a box also opens the mail.

**The 메일 목록 repaints itself every second, and a repaint clears the checkboxes.**
That is the whole difficulty: q-table's ticks live in the element the rebuild
destroys. So `watch()` compares `list_signature()` — the columns the table actually
draws, and nothing else, because a repaint for an invisible change would cost the
user a selection they made — and `rows()` carries the previously ticked ids across
the rebuild by *extending* `table.selected` (the same list object as the `selected`
prop; rebinding it changes nothing). The poll also stops while a dialog is over the
list: rebuilding rows nobody can see costs a query and pulls the ground out from
under the open mail. 실행 runs on the same `LIVE_SECONDS` beat, which is why
`run_summary()` now uses the thread's cached `store()` instead of opening a `Store` —
a fresh one runs `migrate()` and both backfills before it can answer.

**The 대시보드 follows the other screens through `Hub.touch()`, not through sqlite.**
Each page is its own client with its own elements and can tell another page nothing;
the process is all they share. Every screen that writes calls `bump()`, and `home()`'s
`beat()` compares one integer each second, repainting at once when it moved and on the
slow `REFRESH_SECONDS` beat otherwise. Nothing is *lost* without it — every page
re-reads on its own timer and a navigation is a fresh page load — it only decides
whether a deletion lands on the cards in a second or in five. The charts still update
in place; only the text blocks are refreshable.

**The 초안 화면 announces a new draft and never rebuilds itself.** The one thing on
that page is a textarea somebody is in the middle of, and `queue.refresh()` would
replace it with whatever the database last saw — the same edit-eating the window's
`draft_baseline` exists to stop. `watch()` compares the queue's ids and sets a notice
label outside the refreshable; only an empty queue, which has nothing to lose,
refreshes itself.

**The 메모 화면 is that same rule, times the number of cards on it.** Every memo is a
textarea somebody may be inside, so the `REFRESH_SECONDS` tick compares
`note_signature()` — the columns the wall draws, deliberately *including* the text,
because the 메일 detail writes into the same table — and only sets a notice. What does
rebuild is 고정 and 삭제, which move or remove a card and so cannot be done in place;
what is being typed survives them because clicking a button blurs the textarea first
and Quasar flushes a debounced input on blur. **Colour is the exception and must stay
one**: `recolor()` writes the new ground onto the element and swaps the `is-live`
swatch by hand rather than refreshing, because a rebuild there would cost the text for
a change that moves no card. `ui.notify` goes *before* the rebuild in every one of
these handlers, for the reason 업데이트's 지금 확인 learned it.

**A memo is `mail_id`, and that is the whole reason it is not a second 할 일 판.**
The key is `chat.mail_id`'s exactly — a mail's id, or `''` for a free-standing note —
which is what lets the 메일 detail carry the memos written about that mail and the
메모 화면 filter to 메일에 붙임. `Store.delete()` therefore calls `detach_notes()`
rather than deleting them: the analysis, the draft and the chat all came *from* the
mail and go with it, but a memo is the user's own writing and dropping it because they
dropped the mail is the same edit-eating the draft box is guarded against. The 삭제
confirmation (several mails) says so out loud, and 되돌리기 ties each memo back. Subjects come from `Store.mail_subjects()`, one
`IN (…)` shared with `rooms()`, so a memo on a deleted mail is simply absent from the
map instead of a second answer.

**'새 메모' inserts the row, and `delete_empty_notes()` is the other half.** The row
has to exist before the card can be drawn with the caret in it (`autofocus` on the
textarea, never a `run_method` after a `refresh()`), so changing your mind leaves a
blank. It is swept the next time a wall is rebuilt for some other reason — never while
it is on screen, and never on a timer — and the sweep uses sqlite's *two-argument*
`trim`, because the one-argument form strips spaces only and a memo opened and left
alone holds the newline the caret put there. `note_tally()` is not `note_counts()`:
`build()` already has a local of that name feeding the sidebar cache, and a module
function it shadows is a bug waiting for whoever calls it inside that scope.

**메모 is the one page with no sidebar badge, on purpose.** `nav_counts()`' numbers are
all 'what is left'; every memo is just a memo, so the count would never fall, and a
number that never falls is one a reader stops seeing — the same arithmetic that keeps
the 분석 실패 card absent rather than 0. The 메모 wall also overrides `grid()`'s
`auto-fit` with `auto-fill`: fit collapses the empty tracks, so a 고정 wall holding one
memo drew it the full width of the page above a 메모 wall of ordinary cards.

**The 메일 detail is a dialog, and the list is repainted when it closes — if it
changed anything.** Rebuilding the table is also what clears q-table's checkboxes, so
a mail opened to be *read* must not cost the user the selection they made; `touched`
is set by the things that change a list column (처리 상태, 다시 분석, 삭제) and nothing
else. Refreshing while the dialog is open is the same work done where nobody can see
it, behind a dialog that covers the rows.

**금액 is the only place this app adds numbers up, and every rule in `money.py` leans
towards not counting.** Every other answer the analysis produces is a sentence a person
reads and catches when it is wrong; a total does not say that it is wrong. So: two
currencies are **never** added (`$5,000 + ₩5,000,000 = 5,005,000` is not a number, it is
an accident); an amount that will not parse is **dropped, never counted as 0**, because
a total that quietly got smaller is exactly as silent as one that got bigger; a
`needs_review` the model set is taken at its word; an unknown currency is out. And
`totals()` returns the sums **and the skipped count in one dict** on purpose — so a
caller cannot draw the total without the number it left out, which is what
`skipped_text()` puts on screen. `money_value()` refuses '약 90,000', ranges and '9만':
the model reads the mail, this code decides what a number is, and neither guesses.

Three more things hold it up. **A person can correct an amount** (`Store.set_money()`,
which drops `needs_review` and marks `edited`) — without that the feature should not
exist, because a misread 90,000 → 900,000 would stand forever in a total that cannot
say it is wrong. `money` lives **inside the result JSON**, exactly as `events` does and
for the same reason: it repeats, so it cannot be a column, and a table would be a fourth
place to keep in step with `analyzed()`/`reset()`/`delete()` — putting the correction
there too means 다시 분석 clears it with the answer it belongs to. And **every amount
carries its `evidence`**, the mail's own phrase, kept even after a human edit: that line
is what lets a reader decide whether to believe the total at all, and `MONEY_NOTE` says
out loud on the page that this is 분석이 읽은 금액, not 회계 자료. Mail analysed before
the schema grew simply has no `money` and contributes nothing — 다시 분석 is the way in,
as it is for `parsed`'s table text. **Only 입금 carries a colour** in `MONEY_TONES`:
견적·청구·계약 all had one and four accents are none, which is the arithmetic
`ANALYSIS_PARTS` already spends two of four by. It applies harder here — those three
are all money that has not happened yet, so the thing worth telling apart at a glance
is not the kind but whether it is finished, and the kind is what the tag's own text is
for.

**The toast is the only thing this app says outside its own window, and it says it
once.** `Store.unnotified()`/`mark_notified()` existed from the beginning with no
caller; `notify.tell()` is that caller, run by the worker right after analysis. Its rule
is that **every mail it looked at is marked, whether or not a balloon went up** — with
the switch off, with no Windows, with `send()` failing — because the alternative is a
day's worth of 긴급 arriving at once the moment the switch is turned back on, and
because a mail that was urgent three hours ago is not news the list and the 대시보드
are not already holding. Only 긴급 and 높음 go out (알림 for 보통 is just '메일이 왔다',
which the mailbox already says) and a mail already marked 처리 does not, or the toast is
telling the reader about something they just finished. One balloon per cycle, counted —
five separate toasts are four interruptions. `notify.py` imports no toolkit and no
Windows module at module level, exactly as `updater.py` does, so the whole decision is
tested off Windows; `send()` returns False rather than raising, because a notification
that does not appear is an inconvenience and a notification that stops collection is a
fault. The hidden window and tray icon are **created once per process** and cached:
registering the window class twice fails, and destroying the window takes the balloon
with it — `main()`'s `finally` calls `close()` so no ghost icon is left in the tray.

**An attachment's filename is the one string an outsider hands to the filesystem.**
The bytes were in `raw` all along — nothing migrated for 첨부 꺼내기 to work, which is
what keeping `raw` earns a second time — but the *name* comes out of a header a sender
wrote, and `Store.save_attachment()` puts it on disk. `core.safe_name()` is the whole
defence: path separators and control characters are replaced, leading dots stripped so
`..` cannot survive, Windows device names (`CON`, `NUL`, `LPT1` — which swallow a file
whatever the extension) pushed out of the way, and the length capped with the extension
kept. Anything left unusable becomes 첨부파일 rather than raising, because a mail with a
hostile attachment name is still a mail the reader wants to open. Two more things hold
it: each mail extracts under **its own `id`** (our own 24 hex characters, so two
senders' `견적서.xlsx` cannot overwrite each other and the sender cannot reach the
folder name either), and the screen deliberately shows the **sender's** name while only
`safe_name()`'s version touches the disk — a test asserts both halves. `webui.open_file()`
is `os.startfile` in one place now that 설정's 엑셀 열기 and this share it; the helper
never reads the file, and `ATTACH_NOTE` says out loud that attachments are not sent to
Codex, because 'the app analysed my mail' invites exactly that question.

**A 거래처 is an address, never a display name.** `core.address_of()` — moved there
from `excel.py`, where it began as the `mailto:` link's helper, because core cannot
import a screen — lowercases and keys on the address, and `sender_addr` is the column
`Store.senders()` groups by and `search()` filters on. Group on `sender` instead and
one company becomes three: the display name is whatever the sender's client felt like
writing this week, and the same person arrives as `김과장 <kim@x>`, `KIM <Kim@X>` and
bare `kim@x`. The counts come from one GROUP BY — never one query per sender, the rule
`Store.rooms()` already follows — and 미처리/답장 대기 are counted with the very
conditions their own screens use, so a 거래처 card and the list it opens cannot
disagree; a test opens every card's list and compares the totals. The 메일 화면 draws
the active sender as a **removable chip** rather than a dropdown: there is no list to
offer, because the value came off a mail rather than out of a set, but a filter that
can arrive and never be seen is a list quietly missing mail — the same reason 종류 and
우선순위 are dropdowns and not only links.

**A conversation's key is `References[0]`, and that is why nothing has to arrive in
order.** The root mail's own `Message-ID` *is* the first entry of every reply's
`References`, so `core.thread_key()` gives the original and its answers the same key
with no lookup at all — which matters because POP3 promises no order and the baseline
means a thread's opening mail may never have been collected. `thread` and `message_id`
are columns written by `Store.add()` (headers only: there is nothing to wait for
analysis for), and `backfill_threads()` re-parses `raw` for mail collected before them,
which is one of the things keeping `raw` earns. Two details are load-bearing. A mail
whose headers carry nothing keys on **its own mail id**, never `''` — `''` would make
every header-less mail one conversation, and it is also the exact 'never filled' mark
the backfill terminates on, as -1 is for `reply_needed`. And `In-Reply-To` without
`References` is the one case that asks the database: a client that sends only the
parent would otherwise split a three-deep chain, so `thread_key`'s `lookup` walks one
step and falls back to the parent's id, which the parent will match when it arrives.

**The thread's context goes to Codex as summaries, never as bodies.** `thread_before()`
hands `services.thread_context()` the last `THREAD_TURNS` analysed mails before this
one, and what is sent is `summary`/`requests` — answers `analyze()` has already paid
for, exactly as the briefing's input is. Re-sending three bodies is the 240-second
timeout, and it is also the whole `BODY_LIMIT` budget spent twice. `context_size()`
exists because `group_mails()` budgets in characters: context that is not counted is a
batch that quietly goes over `BATCH_CHARS`. `BATCH_PROMPT` gains one line for the same
reason it says 독립적으로 — a thread belongs to *its* mail, and the failure this feature
can cause is the fourth turn borrowing the first turn's deadline.

**'답장 대기' is a filter, not a state, and the one thing it must never claim is that
you did not reply.** This app cannot see sent mail — POP3 reports what arrived, and a
`mailto:` reply never touches this process — so the honest sentence is '아직 완료로
표시되지 않았다', which is what `WAIT_NOTE` says out loud above the panel and what
`BRIEF_PROMPT` tells Codex to write instead of '답장하지 않았다'. Four things hold the
rest of it up. The verdict is the **`reply_needed` column**, denormalised by
`Store.analyzed()` exactly as `category`/`priority` are and cleared back to -1 by
`reset(reanalyze=True)` with the rest of the answer — its default is **-1 rather than
0** because 0 is a real answer ('답장 불필요') and `backfill_replies()` would have no way
to know where it had got to. The judgement itself is `core.waiting_days()`, one function
for the card, the panel, the tkinter list and — through the same `WAIT_DAYS` calendar
cutoff — `state_where()`'s SQL, so the card and the list it opens cannot count different
mail; a test holds those two against each other. `WAIT_DAYS` exists so the number can
reach zero: counting every mail that ever needed a reply gives a card that never falls,
and that is the same arithmetic that keeps 분석 실패 absent rather than 0. And the panel
carries the **완료 checkbox** rather than sending the reader elsewhere, because a list
that only says '늦었다' is a list people learn to skip; it writes the mail's own
`handled`, the field the kanban and the 마감 checklist already move. 답장 대기 is the one
filter value that is *not* a `state_of()` answer — the 상태 column still reads 미처리,
which is true — so `filter_rows()` reads `row_view()`'s own `waiting` flag for it rather
than `matches_state()`, or the fallback window would offer the filter and list nothing.

**A mail card swept off the 할 일 판 is `todo_hidden`, not a deletion.** The board
grows a card for every analysed mail that produced a `next_action`, and before this
the only way to be finished with one was to mark the mail 완료 — a different sentence.
`board()` skips the flag, so `board_counts()` and the 대시보드 tally drop the same card
at the same moment; the mail itself is untouched, and the only way back is the 메일
detail's 할 일 판에 다시 올리기, which is why that button has to live there.

**A 일정, a 할 일, a 거래처 and a 금액 are all added in a sheet, and the sheet is
what made the second question askable.** The rows of placeholders these replace were not
short because the thing being added is simple — they were short because a row of boxes can
only ask for what fits across a card, so a 일정 could not say whether it was finished and
a 할 일 always landed in 대기. `sheet()` is the one frame (TDS dialog: `--r-2xl`, 24px
inside, `--shadow-3`, two 48px CTAs) and `lab()`/`say()`/`mail_picker()` are what goes in
it; four screens share them because a second form language is what one screen labelling
its own fields turns into. The 확인 button is the sheet's single brand fill, 취소 is
`fill-secondary` — a 48px button with no ground does not read as a button.

**시트의 CTA 는 48px 이 아니다 — 48px 은 엄지의 치수다.** TDS 의 48px CTA 는 한 손으로
드는 전화기의 계산이고, 이 창은 1440px 짜리 화면 한가운데 520px 로 떠 있다. 그 안에서
48px/17px 짜리 버튼 둘은 폼 전체보다 무겁게 읽혔다 — `.ma-ask__cta .q-btn` 은 M(40px,
`--fs-b2`, `--r-m`)이고, 그것이 이 앱의 일하는 크기다. 창 밖의 저장 버튼들이 이미 그
크기이고, 전수로 재 보면 이 앱의 버튼은 상담의 보내기 하나만 빼고 전부 32px 이다.
`취소`는 그래도 `fill-secondary` 로 남는다 — 바탕 없는 버튼은 40px 에서도 여백으로 읽힌다.
그리고 창 안의 설명은 위계가 셋이어야 한다: 제목 `--fs-t1` · 라벨 `--fs-b3`(굵게) ·
설명 `--fs-cap`(회색). `.ma-ask__sub` 가 `--fs-b2` 였을 때 제목과 한 칸밖에 차이가 나지
않았고, `say()` 가 라벨과 같은 크기였을 때는 어느 쪽이 묻는 말인지가 크기로 말해지지
않았다.

**버튼의 크기를 정하는 것은 높이가 아니라 그 안의 아이콘이다.** Quasar 는 아이콘을 버튼
글자의 1.715배로 그리므로, 손대지 않으면 13px 짜리 라벨 옆에 20px 이 서고 32px 짜리 동그란
버튼은 그 하나로 칸의 62%가 찬다. '버튼이 크다'는 실은 그 비율이고, `--ic-*` 가 본문
램프와 따로 있는 이유가 여기에 있다 — 버튼의 크기가 곧 아이콘의 칸이다: `.q-btn`(40px)은
`--ic-m`, `.q-btn--dense`(32px)는 `--ic-s`. 이 둘을 고치면 사이트 전체의 버튼이 함께
가벼워지므로, 어느 한 버튼을 따로 줄이는 것보다 먼저 볼 곳이다. 한 가지 덤: `.q-btn` 이
제 `transition` 을 갖게 되었으므로 **제 transition 을 가진 `.ma-*` 버튼은 이름에 `.q-btn`
을 붙여야 한다** — 한 클래스끼리는 뒤가 이기고 `.q-btn` 이 이 파일에서 더 뒤에 있어서,
`.ma-said__copy` 와 `.ma-side__fold` 의 opacity 가 소리 없이 계단을 잃었다.

**hover 가 다시 칠할 때는 시간이 있어야 한다.** 스무 규칙이 `:hover` 에서 바탕이나 글자
색을 바꾸면서 그 변화에 시간을 주지 않고 있었다 — 포인터 밑의 땅이 한 프레임에 회색이
되었다가 한 프레임에 돌아오는 것은 반응이 아니라 깜빡임이고, 이것이 가장 비싼 곳은 읽는
사람의 포인터가 하루를 보내는 두 군데였다: 메일 목록의 모든 행과 대시보드의 집계 줄 넷·
패널 둘. 규칙은 '모든 규칙에 transition' 이 아니라, **hover 에서 변하는 선택자가 여행할 수
있어야 한다** — 그 선택자의 쉬는 규칙이(또는 같은 이름을 이미 쓰는 규칙이) transition 을
들고 있어야 한다. `HoverMotionTests` 가 이것을 붙들고 있고, 선택자의 *마지막* compound 를
보는 것이 그 테스트의 요점이다: `.ma-memo:hover .ma-memo__acts` 가 움직이는 것은
`.ma-memo__acts` 이므로 transition 도 거기 있어야 한다.

**날짜는 브라우저에게 묻지 않는다.** `date_field()` 는 `type=date` 가 있던 자리다. 그것을
두지 않는 이유는 모양이 아니라 말이다: WebView2 가 그리는 그것은 `mm/dd/yyyy` 로 묻고
달력은 영어로 열리는데, 이 앱이 날짜를 적는 자리는 전부 `2026-09-25` 다 — 한 폼 안에서 한
값을 두 가지로 쓰면 읽는 사람이 어느 쪽이 달인지 세어야 한다. 그리고 그것은 `THEME` 이
닿지 않는 유일한 표면이라, 창 안에서 저 혼자 다른 앱의 부품처럼 보인다. 대신 있는 것은
마스크 낀 `ui.input` 하나와 그 옆 아이콘이 여는 `ui.date`(QDate) 하나이고, 값은 양쪽 다
`YYYY-MM-DD` 이므로 `stamp()`·`add_event()`·`add_money()` 는 아무것도 달라지지 않았다.
지키는 것 다섯. **고르는 것과 적는 것 중 하나를 고르지 않는다** — 달력은 아이콘이 열고
(`no-parent-event`), 칸 자체는 늘 받아쓴다: 2026-09-25 를 아는 사람이 달력을 세 번 눌러
찾는 것은 도와주는 것이 아니다. **주는 월요일부터 센다**(`CAL_LOCALE['firstDayOfWeek']`),
일정 화면의 FullCalendar 가 `firstDay:1` 이기 때문이고, 요일 이름은 `WEEKDAYS` 에서 한 번만
옮긴다 — QDate 의 locale 은 일요일부터 세므로 그 순서를 뒤집는 곳이 둘이 되면 9월이 두
가지 모양이 된다. **`CAL_WIDTH` 는 필요하다**: QDate 의 칸들은 flex row 라 자리가 있는
만큼 벌어지고, 폭을 주지 않으면 창 안에서 시트보다 넓은 달력이 열린다. **여섯 줄 자리는
비워 둔 채로 둔다** — 3월처럼 여섯 줄이 필요한 달로 넘어갈 때 창이 자라면 QMenu 는 이미
자리를 잡은 뒤라 다시 잡지 않고 화면 아래로 삐져나간다(고칠 것은 그 예비 높이의 *크기*
였다: Quasar 의 것은 제 44px 짜리 줄로 잰 것이라 `CAL_ROW` 로 줄인 이 격자에서는 쓰이지
않는 한 줄 반이 남았다). 그리고 **발밑에는 격자가 닿지 못하는 값만 둔다** — 오늘과 빈 값
둘뿐이고, 물러나는 길은 따로 두지 않는다: 바깥을 누르거나 Esc 를 누르면 닫히고 그것이 이
창에 대한 모든 사람의 기대다. 시각 칸은 같은 모양의 마스크 낀 칸이고 문자판이 없다 —
14:00 을 적는 편이 언제나 빠르고, 고친 것은 `--:-- --`(오전/오후)이지 위젯이 아니었다.

**메일 붙이기의 칸은 글자마다 다시 만들어지지 않는다.** `panel.refresh()` 가 찾는 칸과
찾은 줄을 한꺼번에 지웠고, 새로 만들어진 칸에는 캐럿이 없다 — 한 글자 적을 때마다 포커스가
빠지는 칸이었다. 고친 것은 둘이고 둘 다 필요하다. 안쪽에 `hits()` 를 따로 두어 `look()`
이 찾은 줄만 다시 그리고(중첩된 refreshable 은 nicegui 가 `prune()` 으로 지워진 컨테이너를
걷어 가므로 `panel` 이 다시 그려져도 겹치지 않는다), 서버가 그 말을 듣는 것을 `PICK_WAIT`
동안 미룬다 — Quasar 의 `debounce` 는 모델 갱신 자체를 늦추므로, 그 사이에는 서버가 이 칸의
존재조차 모른다. 이 두 가지가 이 앱에서 '입력하는 동안 찾는' 유일한 칸의 규칙이고, 같은
모양을 하나 더 만들 때 베낄 것도 이것이다.

**`.ma-menu` 는 제 안에 있는 것만큼 넓다.** 대시보드의 화면 배치 메뉴가 `min-width:184px`
안에서 네 칸짜리 토글을 줄바꿈해 '목록'이 '목/록'으로 뭉개졌다. 고친 것이 더 큰 숫자가 아닌
이유는 한 칸의 폭을 정하는 것이 글꼴이기 때문이다 — Pretendard 가 늦게 오면 이 앱은 맑은
고딕으로 한 번 그려지고(`FONT_PRELOAD` 가 있는 이유와 같은 사정), 그때 맞는 숫자는 다른
숫자다. `width:max-content` 는 어느 글꼴에서도 맞고, 짝이 되는 절반은 `.ma-seg .q-btn` 의
`white-space:nowrap` 이다.

**A mail attached to a 일정 or a 할 일 is a link, never an owner.** `event.mail_id` and
`todo.mail_id` open that mail and do nothing else. The calendar key stays `'@' + rowid`
because `is_event_key()` gates on it, and a mail id there would send 메일 화면 looking for
an id no mail can carry. Moving a hand-written 할 일 card does **not** move the attached
mail's 처리 상태 — that is exactly what tells it apart from the cards analysis makes, and
`board()` carries `mail` separately from `key` for the same reason.

**A 거래처 that was written down and one that was counted are overlaid by address, and
the counts always win.** `merge_contacts()` takes every number from `Store.senders()`'
GROUP BY and only the *name* from `contact`. The other way round and a card's number
disagrees with the list that card opens. A 거래처 with no mail yet draws 받은 메일 없음
rather than 전체 0, because a zero reads as a count somebody took. Deleting one deletes the
name and the memo; the mail and its numbers stay.

**A 금액 somebody typed is not more trustworthy than one a model read.** `money.entries()`
reads the `money` table beside the mail `result` JSON and hands both to `totals()` in one
shape, so nothing below it can tell them apart — because the moment it could, that
difference becomes 'surely a hand-written one can be trusted'. A manual row goes through
the same `money_value()`, so '약 1,200만' is dropped there exactly as it is when Codex
reads it; the sheet says so while you type rather than after you press the button. What it
does *not* carry is `needs_review`: a model being unsure and a person writing something
down are different facts.

**Rows arrive and leave, and only a drop talks to the server.** `.ma-in` lands a new row
from above (`--stagger` between siblings, capped at five so the seventh is a rhythm and
not a delay); `.ma-out` folds a leaving row's own height with `grid-template-rows`, because
`auto` does not animate, and `LEAVE_SECONDS` is what stops the rebuild pulling the list out
from under it. `.ma-turn` is the same length in the other direction, for content swapped in
place rather than a row appearing. The 원문/한글 번역 swap has to re-arm it by hand — a CSS
animation runs when its element is *created* and that swap creates nothing — which is the
same reason `.ma-beam` lives outside its refreshable.

**A memo is dragged by its grip, and 고정 is a wall the drag never crosses.** The
대시보드's rule, and here it earns its keep twice: a memo's body is a textarea, and a card
you cannot select text in is a card you cannot edit. `note_reorder()` returns None for a
drop that moved nothing *and* for a drop whose target is on the other wall, so neither
costs a rebuild — and a rebuild costs whatever somebody was typing. `Store.order_notes()`
writes 1..n over the whole wall rather than one row: `position` 0 means 'nobody has dragged
this wall yet', and a sparse column would leave the untouched cards on the old sort, which
reads as the card jumping somewhere it was not dropped.

**A 직접 추가한 일정 rides in the same field as a mail id, and `EVENT_MARK` is why
that is safe.** Every panel that draws an entry — the calendar, 오늘 일정, the 마감
checklist — holds `entry.mail_id`, so a manual event has to look like one. Its key is
`'@' + rowid`, which a mail id (24 hex characters) cannot be, exactly as `ROOM_MARK`
works for a free-standing 상담 room. `overview.event_lines()` turns the rows into the
일정 sheet's own row shape and hands them to the same `collect()`, so 마감/시작, the
clock and the sort are decided once for both kinds — a manually added deadline that
sorted differently from an analysed one would be the same day drawn two ways. Three
things follow and each is a place it breaks quietly: a manual row must not be *linked*
to a mail (`is_event_key` gates that in `today_rows`, `deadline_rows` and the
calendar's `eventClick`, which would otherwise send 메일 화면 looking for an id no mail
can carry); the 마감 tick routes on `event_row_id` and writes `event.handled` instead
of `mail.handled`; and `overview()` folds the finished ones into the same `handled`
set, because every panel below it asks 'is this one done' of one set. The Excel 일정
sheet is written from analysed mail and never sees them, which is what the README says
out loud.

**The 일정 화면 reloads after a manual event; it does not repaint.** The grid is a
FullCalendar built in the browser from a payload baked into the page by
`ui.add_body_html` — there is no server-side handle on it, and `ui.run_javascript`
cannot draw it (see the invariant above). `manual_panel`'s `on_change` is therefore
`ui.navigate.to` of this same path. That is the cost of the payload-in-the-page rule,
not an oversight.

**분석 결과 is blocks, and the accent is spent on two of them.** It was four
`ui.label` pairs in a column and read as one wall of text: the headings were the only
thing dividing 요약 from 다음 행동 and they were 11px grey. `ANALYSIS_PARTS` holds the
order, the icon and the accent; `analysis_blocks()` drops the empty ones, and only
요청사항 (what they asked) and 다음 행동 (what you do) carry a colour — accenting all
four is accenting none, which is the same arithmetic as 시작's hue on the calendar.
`PART_TONES` is checked against `ANALYSIS_PARTS` by a test for the reason `CARD_TONES`
is checked against `card_rows()`. `event_kind()` gives an analysed event the calendar's
own kind, and calls one 확인 필요 when *neither* date parses even if Codex did not say
so — the card is then the only place that can tell the reader why that event is on no
calendar, which is the one thing the calendar itself cannot say.

**A table cell that emits nothing joins its neighbours.** `TextHTML` gave `br p div
tr li` a newline and `td`/`th` nothing at all, so 수주번호 A26090135 beside 공급가액
90,000 reached Codex — and 원문 — as `A2609013590,000`, one run with no way back to
the two figures. Hiworks states 수주·견적·정산 in tables, so this was quietly costing
accuracy on exactly the mail that carries numbers. Rows are collected now and
`table_text()` decides between two shapes: a Markdown grid, whose separator row is
what tells a model which column a cell is in, and — for anything under `TABLE_SHAPE`
— plain lines. That second case is not a fallback but the common one: mail HTML wraps
bodies and signatures in single-cell tables, and a grid drawn round a signature is
noise, which is also why a layout cell keeps its own line breaks while a grid cell is
squashed to one line. A nested table is rendered when its own `</table>` is seen and
written into the cell holding it, so the real table inside a layout wrapper survives.
`parsed` is written once by `Store.analyzed()`, so mail analysed before this keeps the
old run-together body until 다시 분석; `raw` is still there, which is what makes that
possible.

**원문 draws the table back, and never the mail's own HTML.** `body_blocks()` splits
the body into `('text', …)` and `('table', rows)` by finding the Markdown `table_text()`
wrote, and `body_panel()` builds a real `<table>` out of elements — the cells go in
through `ui.label`, so markup a sender wrote cannot reach the DOM and the panel needs
no sanitiser of its own. Rendering the mail's HTML instead would: that is the whole
reason this goes the long way round. A table is claimed only when a header, the rule
under it and a row are all three present, because a sender may well write a line that
begins and ends with a pipe, and drawing a grid round that is the panel inventing a
table nobody sent. The class is `.ma-sheet`, not `.ma-grid` — that one is `display:grid`
and every layout on the site uses it — and not `.ma-table` either, which is the 메일
목록's, with a pointer cursor and a row hover for rows that open something. The mail
decides how many columns it has, so `.ma-sheet__wrap` scrolls sideways on `.ma-scroll`'s
own thumb rather than the dialog doing it.

**Deleting mail keeps its `seen` uid.** `Store.delete()` drops the mail row and the
chat hung off it, and deliberately leaves `seen` alone: the mail is still on the POP3
server, and forgetting the uid means the next poll collects and analyses the very mail
the user just threw away. Rows already written to the workbook stay there — Excel does
not read this database.

**'지금 가져오기' opens a `Store` of its own.** It runs through `nicerun.io_bound`,
which is a pool thread, and a sqlite connection cannot cross threads — the page's
`store(directory)` belongs to the event loop's. It also only collects: analysis is the
worker's and takes minutes per mail, which is why `collect_text()` says so out loud
when the collector is stopped. When the worker *is* running the button wakes it rather
than opening a second POP3 session against the same account.

**A Codex answer is rendered by `rich_text()`, never by `ui.markdown`.** The
difference is not the Markdown — it is that `nicegui.elements.markdown` imports
markdown2 *and pygments*, and pygments is 8.7MB that UI-PLAN's 1단계 measurement
listed as removable precisely because nothing imports it. Reaching for `ui.markdown`
quietly welds it into an unsigned installer whose download size is the user's first
friction. `rich_text()` escapes first and then emits only `<p> <br> <ul> <ol> <li>
<b> <code> <pre>`; `ui.chat_message(text_html=True)` hands that to DOMPurify in the
browser, so sanitising is a second lock rather than the only one — which is why
`selftest`'s `check_chat` fails the build if `dompurify.mjs` or `elements/html.js`
stops shipping.

**`chat.mail_id` is the room key, and always was.** A mail's id, or `''` for 일반
상담 — which is why the 상담 thread list needed no migration of what is already
stored. A free-standing 새 대화 is the third kind and the only one that owns a name,
so `chat_room` holds nothing but that; its ids start with `core.ROOM_MARK`, which a
mail id (24 hex characters) cannot. `Store.rooms()` is one grouped query plus one
`IN (…)` for the subjects, never one query per room. `name_room(..., only_if_unnamed)`
puts the guard in the UPDATE rather than in a read-then-write: a second question sent
while the first was still being answered would otherwise rename the room out from
under the title it had just taken. `drop_room()` refuses anything without the marker,
because a mail's thread goes with the mail and that button must not be able to reach
it.

**A 상담 answer belongs to the room it was asked in.** `ask()` captures `state['room']`
before the await, not after: a reply takes tens of seconds and the reader may well
have moved on. It is stored against the captured room either way, and `thread.refresh()`
is skipped — with a notice instead — when the open room has changed, or the answer
would be painted into somebody else's thread. Switching rooms redraws `thread`,
`rooms` and `head` rather than navigating, so a half-typed question survives it.

**A mail's thread has a name before it has a turn.** `Store.rooms()` groups `chat`,
so a thread opened from 메일 is in no list until the first question is stored — and the
head read (제목 없음) for the whole of the first answer. `current()` falls back to the
mail's own subject and puts the shaped row at the top of the list as well, so the thread
being read is not the one row the list does not have.

**`ui.clipboard.write()` is not awaitable.** nicegui 3 returns None from it, and the
`await` that used to sit in front of it raised inside the handler — which killed the
`ui.notify` after it, so 복사 copied and said nothing, with the error only in the log.
The 상담's 답변 복사 copies `text`, never `rich_text(text)`: what is on the clipboard
should be what Codex wrote, not the HTML the bubble was drawn from.

**Never build a `ui.timer` inside a handler that has just called `refresh()`.** The
timer takes its client from whatever slot is current, `refresh()` has deleted that
slot, and the `RuntimeError` it raises kills the rest of the handler — in 상담 that
left `busy` True and the composer disabled with no way back except a reload, and
nothing on screen said so. `scroll()` is `async` and awaits `asyncio.sleep` instead:
the tick it needs before `scroll_to` costs nothing and creates no element.

The same rule covers `ui.notify`, and 업데이트's 지금 확인 is where it was learned:
`refresh()` before `await` deleted the button the handler was running in, so the
`ui.notify` after the await could not resolve `context.client`, and the
`RuntimeError` killed the rest of the handler — leaving '확인하는 중입니다…' on
screen for ever with no error anywhere a user could see. Refresh *last* in a handler,
and say the in-between things with `set_text()` on a label that lives outside the
refreshable. A plain element method (`set_text`, `props`, `disable`, a dialog's
`open`) needs no client and is always safe; anything under `ui.` does.

**Korean never goes into a `strftime` format.** Windows encodes the format string
with the locale codec, so `time.strftime('마지막 확인: %Y…')` raises
`UnicodeEncodeError` on any PC that is not set to Korean — and on CPython 3.11 that
includes the CI runner, where it is a Windows-only test failure the dev box cannot
reproduce. `updater.checked_text()` concatenates the label instead. `local_text()` in
`core.py` is the same rule: every pattern it is given is ASCII.

**The frame's size is `webui.WINDOW`, and both windows use it.** pywebview opens at
800x600 unless told otherwise, which puts 대시보드's two columns and 메일's six-column table
inside a scrollbar from the first launch. `serve()` passes `window_size(screen_size())`
into `app.native.window_args`, and `app.py` asks tkinter for the same number — importing
it from `webui`, which costs nothing because that module imports no toolkit at module
level. Both clamp `min_size` to the opening size: on a small screen a minimum larger
than the window is what pywebview obeys, and the title bar ends up below the desktop
where it cannot be dragged back.

**오늘 일정 reads `overview()['events']`, which is what the calendar draws.** Not a
query of its own: the 대시보드 and the 일정 화면 must not be able to disagree about what
is on today. It keeps 시작 where the 마감 panel below it drops it — the two answer
different questions ('오늘 무엇이 있는가' against '언제까지인가') — and drops a handled
mail exactly as `calendar_events()` does. `day_title()` builds '9월 14일 (월)' by hand
from `WEEKDAYS`: Korean in a `strftime` format is the Windows crash above.

**`overview()['cards']` holds exactly four, and that is a layout contract.**
`App.paint_overview()` in `app.py` walks a fixed list of four tkinter labels, so a
fifth key added to that dict is drawn nowhere and silently lost. The web page's fifth
card, 분석 실패, is therefore a separate `'failed'` count that `webui.card_rows()`
appends — and appends only when it is non-zero, because a card reading 0 every day is
how a reader learns to stop looking at that corner. `CARD_TONES` is checked against
`card_rows()` and not against `['cards']` for the same reason.

**The 대시보드 할 일 tally goes through `board()`, never through SQL.** `board_counts()`
calls the same function the kanban renders from, so the two cannot disagree about what
counts as a card — a mail whose analysis produced no `next_action` is not one, and no
`COUNT(*)` on `handled` knows that. The same rule makes `home()`'s `read()` fetch rows
and todos itself instead of calling `snapshot()`: the tally needs the rows the overview
already read, and a second `page()` every five seconds reads the whole mailbox twice.

**The 마감 checklist keeps what the card drops.** `overview.deadlines()` and
`past_due()` filter handled mail out because the 대시보드 cards count what is *left*;
`due_window()` deliberately keeps it, because a tick that deleted its own row would
move the progress bar with nothing left to point at. So the panel and the `…일 내
마감` card beside it show different numbers on purpose — filter the list to match the
card and the bar reads 0% forever. What bounds the noise is the window: an unhandled
miss never falls off however old, a finished one only lingers while it is inside the
same 7/14/30-day window the toggle is showing. The tick writes the mail's own
`handled` — the field the kanban moves — so the two screens cannot disagree, and a
mail carrying several deadlines moves all of its rows at once.

**The kanban's drag never talks to the server until the drop.** `dragover` fires
once per frame while the pointer travels, so the highlight is a `js_handler` that
only adds a class — give any of `dragover`/`dragleave`/`dragstart`/`dragend` a Python
handler and a single card's travel becomes hundreds of websocket messages, to decorate
a board that is rebuilt from sqlite anyway. Only `DRAG_DROP` calls `emit`. The card's
identity rides in the drag's own `dataTransfer` (`drag_payload`, id last so a mail id
holding a colon survives the split), which is also what lets `drag_drop()` drop a card
returned to its own lane instead of rewriting the state it already has. The chevron
buttons stay: `shoot.ps1` cannot click, so drag is the one thing on this page no test
covers, and it must not be the only way to move a card.

**오늘의 AI 브리핑 is the worker's, once a day, and always behind analysis.**
`worker.run()` builds it at the *end* of a cycle and `overview.briefing_due()` is the
whole trigger: a date stamp in `meta` is what makes it daily — the loop already wakes
every `interval`, so there is no scheduler — and `pending` is what makes it wait.
`services.codex_slot()` is a `BoundedSemaphore(1)` and `briefing()` can hold it for 240
seconds, which at nine in the morning is the queue of mail nobody has read yet. Three
things follow. `BRIEF_HOUR` keeps a briefing written at 03:00 from being what the reader
finds at nine. A failure sets `next_briefing` rather than retrying on the next
180-second cycle. And 다시 만들기 is a *booking* — it writes `briefing_ask:<account>` and
calls `Hub.wake()`, exactly as 다시 분석 does, because the page cannot hold that slot for
four minutes inside a shell that repaints every five; `briefing_text()` says which of
the two sentences applies, and the worker clears the flag *before* the attempt so a
failed request does not re-fire for ever with nobody having asked again.

**A briefing's input is analysed answers, never mail.** `overview.briefing_input()` is
pure and tested, and every field in it came out of a `result` JSON that `analyze()`
already paid for. `BRIEF_OPEN`/`BRIEF_EVENTS`/`BRIEF_DRAFTS`/`BRIEF_TEXT` hold it to
roughly 8-12KB, which is where the answer stops getting sharper; thirty bodies at
`analyze()`'s own `BODY_LIMIT` is the 240-second timeout instead. What the
caps cut is reported in the payload's own `truncated`, because a model that saw thirty
of eighty-seven has to be able to say '그 외 57건' rather than write '조용합니다' about
the thirty. `briefing_view()` then re-clips on the way out: the schema constrains shape,
not length, and the card is a card. `plain_title()` moved to `calendar_sheet.py`
beside `MARKERS` when the payload started stripping ■/▶/◆ as well: `overview.py`
cannot import a screen, and two copies of that strip is how the marker comes back.

**The 브리핑 card's frame is built outside the refreshable.** A CSS animation restarts
from zero every time its element is created, so `.ma-beam` inside `brief_block()` would
jump back to the top of its lap on every five-second repaint — the same failure the
charts beside it avoid by being updated in place. `briefing_frame()` is therefore called
once by `home()` and `briefing_body()` is what refreshes inside it. The beam itself is a
conic gradient turned by an `@property`-registered angle and masked down to the 1px
border, which is why there is no extra element and nothing to lay out; without the
`@property` registration the ring simply sits still, which is the fallback and not a
break. One card carries it and a test holds that to one, for the reason 분석 결과 spends
its accent on two blocks of four.

**A stale briefing says which day it is for.** `briefing_view()` keeps `day` beside the
text rather than checking it away, and `stale_text()` is the '2일 전 브리핑입니다' band —
a card that showed yesterday's without saying so is the same silence a 지금 확인 that
claimed 최신 버전입니다 behind a dead proxy was. `briefing_empty()` is the other half:
three reasons (no mail, no collector, before `BRIEF_HOUR`) and never blank space.
`local_text` gives the clock and `day_title()` builds the Korean date by hand, because
Korean in a `strftime` format is the Windows crash above.

**먼저 볼 메일 is the mail's subject; the reason is what the hover is for.** The pin
drew Codex's `reason` until 0.8.2 — four chips, each a sentence about a mail, none of
them saying *which*. `watch_pins()` names it from `mail_tip()` and `briefing_card()` is
the one impure line that joins the two: the ids are not known until the stored JSON has
been read, which is why they cannot be a parameter of `briefing_view()`, and it is one
`Store.mail_cards()` for the whole card rather than a `detail()` per pin per beat. A pin
whose mail has been deleted since is dropped rather than drawn, exactly as a pin on a
manual 일정 is: a chip that opens an empty 메일 화면 is worse than one that is absent.

**The 브리핑's sections are marked by position, never by title.** `BRIEF_MARKS` gives
the first section 우선(red), the second 할 일(brand) and the third 일정(amber), and
`briefing_view()` attaches them *after* the empty ones are dropped — the mark belongs to
the place the reader sees, not to the index in the JSON. By position because Codex names
its own sections: the schema constrains shape, not wording, so a title match would turn
back into four identical blue headings the first time it reworded one. The fourth carries
no colour, for the reason 분석 결과 spends its accent on two blocks of four.

**A 분포 막대 is a link, and `triggerEvent` is the half of it that is easy to lose.**
The counts were the one thing on the 대시보드 a reader could not act on — the cards have
been links since D2 — so `bar_link()` wires `componentClick` to `/mail?category=…` /
`?priority=…`. Four things hold it up. The filter is `Store.search()`'s own
`category`/`priority` **columns**, which `analyzed()` writes out of the same result
`counts_by()` counts, so the bar and the list it opens cannot be counting different
mail; a filter re-read out of the `result` JSON would drift the first time one of them
was backfilled. `bar_option`'s `yAxis.triggerEvent` is what makes the axis label
clickable, and it is not decoration: the `showBackground` track is zrender's own and
carries no event, so a 0 — 긴급 0 is exactly the row a reader wants to open — and the
empty part of any short bar are reachable through the label alone. `BAR_EVENT` names
the three fields the click carries, and nicegui sends **only** what a handler asks for:
with no args list the whole ECharts params object is stringified and throws on its own
circular reference, in the browser, where nothing on the server hears it. And
`BAR_FILTERS` is held against the charts' own names and against `DEFAULT_LIST` by a
test, the way `core.STATES` is held against `STATE_SQL`. The 메일 화면 draws the two as
dropdowns rather than letting the link be the only way in: a filter that can only
arrive and never be seen is a list quietly missing mail. What the link sets lasts for
that visit only — `remember()` is not called for a query parameter, exactly as the
cards' `state=미처리` has always worked — and only a dropdown the reader touched is
kept in `app.storage.user`.

**화면 배치 moves the cards; it never rebuilds them.** `home()` builds three
`.ma-stack`s and hides the spare, wraps every unit in its own `.ma-slot`, and `arrange()`
calls `Element.move()` — so changing 1:1 to 1:1:1 keeps every canvas, the 마감 창 and the
수집 기록 fold, which is the same reason `paint()` writes chart options in place. A
`ui.navigate.to` would have been shorter and would have taken all three. Three things
follow. The slot is a box of its own and **not** the refreshable's own container:
`refresh()` replaces the card inside it on every beat, and what survives a repaint is
the only thing a move — or later a drag — can hold on to. All three stacks are built
even when two are used, because a stack created on demand has nowhere to be moved
*from* when the reader goes back. And a canvas does not re-measure when its container
changes width with the window the same size, so `arrange()` ends in
`run_chart_method('resize')`; nothing else is going to tell it. `.ma-split` is
`repeat(2,minmax(0,1fr))` for the reason the whole thing is possible at all — at
1.35:1 the left column was the charts' and the right the panels', and a card changed
shape when it crossed. `HOME_LAYOUT` keeps one plan per column *count*, never one
shared order, or switching 2↔3 and back scrambles both; a test holds every plan
against `HOME_BLOCKS` the way `STATE_SQL` is held against `STATES`.

**메일 종류·우선순위 are rows by default, and the reason is a 0.** `tally()` draws the
same picture `bar_option` does — `bar_rows()` feeds both, off the same counts — but each
row is a `ui.link`, so 긴급 0 keeps a full-height click target. A 0 *bar* draws nothing,
which is the whole reason `yAxis.triggerEvent` exists: it leaves an 11px axis label
doing the job. The canvas form stays on offer because 통계 draws the same two charts
through the same `bar_link`, so none of `BAR_EVENT`/`clicked_bar()` was going to be
deleted anyway — and `clicked_bar()` reads a pie's click unchanged, which is what lets
도넛 reuse `bar_link` too. `kinds_unit`/`ranks_unit` are the refreshables that branch:
in the DOM forms the beat refreshes them, in the two `CANVAS_FORMS` `paint()` writes
options in place — refreshing there would drop the canvases and replay their entry
animation every five seconds.

**합산 and 도넛 are allowed only because the legend is under them.** Neither can draw a
0 — there is no segment and no slice to hit — so `count_legend()` puts the names in rows
below, each one an `<a>`, and a 0 row wears 그림에 없음. Take the legend away and both
forms are exactly the failure 목록 exists to prevent. Two more things hold them up. The
2px `gap` on `.ma-comp` and the donut's `padAngle` are structure, not decoration: 보통
`#4b5563` beside 낮음 `#808080` is ΔE 15.6, and two greys that touch have no edge at
all. And 메일 종류 has no palette of its own — `STATUS` is a *status* palette and must
not be borrowed for categories that mean no such thing — so `SEGMENT_TONES` is the one
categorical palette in the app. Six steps of one blue was tried and measured out: 공지
beside 기타 at ΔE 7.6 for normal vision against a floor of 15. What replaced it is
**ordered so no neighbouring pair is the weak one** (worst adjacent 20.3 normal, 18.9
deutan), handed out by `CATEGORIES`' fixed position and never by count, and a test
re-runs the same OKLab arithmetic rather than trusting the comment. Three of the six sit
under 3:1 against the card, and that is legal **only** while the picture is not the only
label — which is the second reason neither form may be drawn without `count_legend()`.
Judged on every pair rather than neighbours it fails, on two blues at ΔE 6.3; so does
every six-colour set, the one shipped before it included at deutan 0.4, because the
all-pairs gate is for scatter and choropleth and caps at three series.

**A card is dragged by its grip, and only the drop reaches the server.** `.ma-slot__grip`
is a 14px band over the card's own top padding, which is what lets every panel be
draggable without any of them knowing: a whole-card drag would fight the 마감 tick, the
7/14/30 toggle and every link inside. `dragover` fires once per frame, so
`SLOT_OVER`/`SLOT_LEAVE`/`SLOT_END` and `slot_drag_start()` are `js_handler`s and only
`SLOT_DROP` calls `emit` — the kanban's rule, and here the stack under each card is a
drop target too, so `SLOT_DROP` also calls `stopPropagation` or a drop *on* a card would
also append to its column. That `stopPropagation` is why the `is-over` sweep lives in
`SLOT_END`: the stack added the class on the way in and never hears the drop.
`home_plan()` repairs whatever was stored rather than trusting it — an unknown key is
dropped, a known one the saved order never mentioned is appended where the default
wanted it — and `home_reorder()` returns None for a drop that moved nothing, exactly as
`drag_drop()` does for a card returned to its own lane.

**A class name reused in `THEME` loses silently.** `.ma-bars` was `.ma-tally` until the
count rows came out side by side: the 할 일 판 tally had owned that name since before,
its `display:flex` sat later in the one stylesheet, and it beat the `display:grid` above
it with nothing on screen or in a test saying so. It happened twice more while TDS was
being applied — a new `.ma-chip` for the picked mail beat the header band's status chip
and made 수집 멈춤 44px tall and brand-blue, and a new `.ma-sheet` for the dialog beat
원문's own table. Both are `.ma-held` and `.ma-ask` now; that TDS calls a component
'chip' or 'sheet' does not mean the name is free in this file.

`ThemeCollisionTests` is what should have caught them and did not, for two reasons now
fixed. It walked `THEME` without stripping comments, so the text swept up before a `{`
carried whatever comment sat above the rule and two `.ma-chip`s never compared equal.
And it only looked at `display`, which is the cheapest tell rather than the only one —
that collision also moved background, colour, padding and min-height. It now also fails
on any property given twice to one selector by two **standalone** rules. Standalone is
the whole distinction: a grouped base rule handing one property to a list, then a
narrower rule overriding it for one of them (`.ma-sheet td, .ma-sheet th` then
`.ma-sheet th`), is the deliberate pattern and stays legal.

**일별 처리량은 한 색조의 세 단계이고, 세 가지 색이 아니다.** 수집 → 분석 → 반영 은
순서가 곧 뜻인 파이프라인이라 색이 할 일은 '어느 것이 무엇인가'가 아니라 '어디까지
갔는가'이고, 이 카드가 묻는 질문 — 수집기가 따라가고 있는가 — 의 답은 옅은 선과 짙은 선
사이의 *간격* 그 자체다. 세 색이던 시절(브랜드 파랑 · grey-700 · green-500)의 값은 팔레트
잣대를 두 군데서 통과하지 못했다: grey-700 은 C 0.028 로 채도 바닥(0.10) 밑이라 색으로
정체성을 나르지 못하고 — 화면에서 그것은 '분석'이 거의 검정 실선이라는 뜻이다 — 분석과
반영 사이가 일반 시야 ΔE 14.9 로 15 바닥 밑이었다. `toss_design.md` 도 같은 쪽을 말한다:
막대는 grey-200 바탕에 강조하는 것만 브랜드 블루이고, 색으로 계열을 가르지 않는다. 지금
값은 ordinal ramp 의 넷 — 단조 L · 인접 ΔL ≥ 0.06 · 옅은 끝 대비 ≥ 2:1 · 한 색조 — 를
전부 통과하고 `TrendRampTests` 가 그것을 들고 있다. 세 가지가 따라온다. **`TDS_BLUE_300`
은 문서에 없어서 뽑은 단계다** — TDS 는 브랜드 블루의 step 을 50/500/600/700 만 내놓고
"blue-100~400 의 OKLCH 는 surface 되지 않았다"고 적어 두었으므로, 실제로 그려지는 blue-500
의 색조(258°)를 잡고 L 만 0.76 으로 올렸고 그 OKLCH 를 `style.py` 에 적어 두었다. **면은
짙어질수록 물러난다**(`TREND_WASH`): 한 색조라 겹친 면은 정보가 아니라 그냥 짙어지고,
셋 다 0.08 이던 값으로는 아래쪽 절반이 고르게 파란 덩어리가 되어 파스텔로 고른 색이 파스텔
로 보이지 않았다. 그리고 **초록은 돌아오지 않는다** — 이 앱에서 초록은 '됐다'이고 옆 카드의
완료 태그가 이미 그 색이다(테스트가 그것도 붙든다). 파랑·보라 조합을 먼저 재 봤고 그쪽은
deutan 에서 ΔE 2~3 으로 무너진다.

**The 대시보드 charts are updated, not rebuilt.** `home()` creates its four `ui.echart`
elements once and `paint()` writes new options into them every `REFRESH_SECONDS`; only
the text blocks are `@ui.refreshable`. Wrapping a chart in a refreshable drops the
canvas and replays the entry animation on every tick, which on a 5-second timer reads
as a page that will not sit still.

**An entry that knows its time is a timed event.** `calendar_sheet.Entry` carries
`clock` beside the label because the label is built for an Excel cell, which has
neither an icon nor a slot to sit in and so spells everything out. `calendar_events()`
turns that into a real `start` with `allDay: False`: while every event was allDay, 주
stacked a 14:00 웨비나 in the 종일 band and left the 2pm row — the only thing a week
view is for — empty. `event_title()` then takes the clock back off the title, because
the slot and `eventTimeFormat` already say it; `clean` keeps it for the tooltip, which
has no slot. 주 is also the one view with 24 hours behind it, so `datesSet` swaps
`height` to a fixed number there (the grid gets its own scroll, which is what makes
`scrollTime` mean anything) and back to `'auto'` elsewhere — and `scrollToTime` is
called *after* the tick, because `setOption` rebuilds the scroller it scrolls.

**Kind is carried by `KIND_ICONS` and three hues, not by three sizes of glyph.**
마감 is red, 시작 is `LINK` blue and 확인 필요 grey — 시작 used to share `SOON` with
'높음', and beside URGENT's deep red an amber block is the same colour at a glance,
which on the calendar is exactly where the two sit side by side. The web draws a
Material icon of one size (`eventContent` builds nodes, never innerHTML: the title is
whatever the sender wrote); Excel keeps ■/▶/◆, one cast and one width. `legend_text()`
counts its colour offsets off the string rather than striding by a constant.

**The 일정 tooltip is the page's own, and there is exactly one of it.** `info.el.title`
was the desktop's: it waits a second, wraps where it likes, and cannot show the kind's
colour. `showTip()` fills one `div.ma-tip` — one for the page, not one per event,
because a month view mounts and unmounts hundreds — measures it *after* the content is
in so it can be clamped to the viewport, and `hideTip()` is wired to `scroll`
(capturing), `resize`, `datesSet` and `eventClick`, because a tooltip anchored to an
element that has been scrolled away or rebuilt is pointing at nothing. The title comes
from `extendedProps.clean`: `calendar_sheet` puts ■/▶/◆ on the front of a label so an
Excel cell can say 마감·시작·확인 필요 in one colour, and beside `KIND_ICONS` and the
kind spelled out that marker is the same thing said twice. `plain_title()` strips it
everywhere on the web — the tooltip, 오늘 일정, the 마감 checklist and 지난 마감 — each
of which draws the icon instead.

**A page must not depend on `ui.run_javascript` to draw itself.** The calendar's
first attempt passed its events that way and nothing ever rendered: the call needs a
connected client, and by the time one exists the page has been built and handed over.
The payload rides in `ui.add_body_html` instead, the `<script src>` goes in the
*head* so the library is defined before anything calls it, and the initialiser
retries while Vue mounts the div, then writes `data-state` so a failure is visible
instead of silent.

**The window is the web screens; `app.py` is the fallback, not the default.**
`main()` still owns the crash hooks, the mutex, `update.sweep()` and the installer
launch in its `finally`; what changed is what it opens. `native_ready()` decides:
`--window`, or a `webview` that will not import, takes `open_window()` and the tkinter
`App` exactly as before. Do not delete `app.py` — it is the only thing a PC without a
WebView2 runtime can still show, and nothing in CI ever opens a pywebview frame, so
the fallback is the only tested-by-a-human path on such a machine. Both paths hand
`main()` the same `pending` dict, because the `finally` must not care which ran.

**A windowed build may have no `sys.stdout` at all.** `MailAssistant.exe` is built
`console=False`, where PyInstaller can leave `sys.stdout` and `sys.stderr` as `None` —
and uvicorn's logger and nicegui's own startup line both write to them. The tkinter
window never printed, so this only became load-bearing when the screens became the
window: `route_output()` runs before `update.sweep()` and points both at
`window.log`, truncated per launch so it cannot grow. Remove it and the app dies
before anything is drawn, with a traceback only `entry_gui.py` would catch.

**Both exes carry nicegui now.** The GUI `Analysis` used to list `'nicegui'` in its
excludes, from when `MailAssistant.exe` was tkinter and only the tools exe served
pages. Left in place it would have frozen a window that cannot import its own window —
and nothing but a real Windows build would have said so.

**The update check has a beat, and it is the shell's.** `update.check()` was called
in exactly two places — `home()`'s once-only timer and `App.boot()` — so an app left
open, which is what a mail poller is, only ever checked at launch: CHECK_SECONDS could
pass all week with nobody asking, and 지금 확인 was the only way to learn about a
release. `Updater.watch()` is that beat's look, and it is deliberately *not* forced —
`check()`'s own six-hour gate is what decides whether a beat costs a request, so
`WATCH_SECONDS` only decides how soon after the gate opens somebody hears. It lives in
`update.py` because both windows read it. Three things follow. The timer is in
`shell()`, not on the 대시보드, because the shell is the one thing every page has. It
never opens the dialog — that one lands at launch on a page nobody has typed into, while
this one can arrive over a draft, a memo or a half-written 상담 question; the pill and a
`ui.notify` say it instead, and the pill needs no wiring because `chrome()` already reads
the same `offer`. And `watch()` returns None while an offer is on the table or a download
is running, or a beat would re-offer what the reader is already looking at. The tkinter
fallback repeats the same beat with `root.after`, rescheduling *before* the check so a
raise cannot make one beat the last.

**The update offer is a state machine in `updater.py`, not in a screen.** `Updater`
holds `offer`, `state`, `progress` and `message`, and — the part `main()` depends on —
`installer` and `autostart`. Both windows drive the same object, so the install order
is identical either way: the screen stops the worker, brings the server down with
`app.shutdown()`, and only then does `main()`'s `finally` close the mutex and launch
Setup. Nothing in `updater.py` imports a toolkit, which is what lets the tests cover
every state off Windows.

**The `Hub` owns the worker; a screen only watches it.** `Hub.start()` returns
False when a worker is already running, which is what stops a second screen from
starting a second poller, and `App` no longer holds the thread or the stop/wake
events. Screens call `subscribe()` for a queue of messages, and `publish` is the
`notify` the worker was always given. The sentinel `None` is sent *after*
`running()` has already gone False, so a screen reacting to it is never told the
worker is still alive.

**Every thread that logs must release its `LogStore`.** `Hub.store()` keeps one
connection per thread in a `threading.local`, because sqlite connections are not
shareable; `Hub.release()` closes the calling thread's, `work()` calls it in its
`finally` and `close()` calls it for the screen. Skip it and Windows holds
`mail.db` locked for the life of the process — the tests catch this only when they
run on Windows, where `TemporaryDirectory` cleanup fails with WinError 32.

**One Codex process at a time.** `services.codex_slot()` guards a
`BoundedSemaphore(1)`, because analysis, the login check and anything added later
share one account and one usage quota. `analyze()` waits by default; the indicator
asks with `check_login(timeout=LAMP_WAIT)` and reports 확인 중 rather than queueing
behind a 240-second analysis. `CodexBusy` subclasses `RuntimeError`, so catch it
*before* the `RuntimeError` branch or 'busy' is reported as '로그인 필요'.

**A worker test that does not patch `write_briefing` spends real Codex quota.**
The end of a cycle builds the day's briefing, and `briefing_due()` is satisfied the
moment the analysis queue is empty — which is exactly what a test that analyses
successfully leaves behind. `mail_assistant.worker.briefing` is not patched by patching
`analyze_one`, so the call goes out to the real CLI on the developer's own account: the
suite ran in 13 seconds and then in 109, and the difference was real analyses nobody
asked for. Every helper that calls `worker.run()` patches `write_briefing`.

**Every list query needs `rowid` as its last tie-break.** `received` is written by
`now()` when the mail is stored, and a Windows clock ticks about every 15ms, so one
poll cycle gives every mail it collected the same string. `ORDER BY received DESC`
alone then has nothing left to decide with and sqlite may return a different order on
each call — the list reshuffling between two refreshes, and a Windows-only CI failure
that does not reproduce on the dev box. `page()`, `search()` and `unedited_drafts()`
all end `, rowid DESC`, which is the order the mails actually arrived in.

**그리고 그 동점이 순서가 아니라 *소속*을 정하는 자리라면 `WHERE` 쪽에 있어야 한다.**
같은 15ms 짜리 시계인데 고장이 조용한 쪽은 이쪽이다. `thread_before()` 는 '이 메일보다
먼저 온 같은 대화의 메일'을 `received<?` 로 골랐고, 한 번의 수집이 원 메일과 답장을 같이
가져오면 — 흔한 일이다 — 둘의 `received` 가 같은 문자열이라 원 메일이 **제 대화에서
빠졌다**. 답장은 맥락 없이 분석되고, 그것이 화면에 아무 표시도 남기지 않는다: 맥락이 빈
것은 첫 메일도 마찬가지이기 때문이다. `References[0]` 규칙으로 얻은 것을 마지막 한 줄에서
잃던 자리다. 지금은 `(received, rowid) < (SELECT received, rowid FROM mail WHERE id=?)`
이고, 그래서 `thread_before()` 는 시각이 아니라 **메일의 id** 를 받는다 — 제 행과 비교하는
것이 저를 제 맥락에서 빼내는 방법이기도 하다. 재현은 Windows 가 필요하지 않다:
`core.now` 를 한 값으로 묶으면 리눅스에서도 그대로 0줄이 나오고,
`test_a_thread_collected_in_one_cycle_keeps_its_context` 가 그 형태다. CI 의 Windows
다리에서 이것이 릴리즈 빌드를 한 번 떨어뜨렸는데, 우분투 다리는 시계가 고와서 통과했다 —
'dev box 에서 재현되지 않는 Windows 전용 실패' 의 교과서적인 모양이다.

**Schema changes are `ALTER TABLE ADD COLUMN` only.** `Store.migrate()` adds what is
missing to `mail`, and `SIDE_COLUMNS` does the same for the tables that are not `mail`
(`event.mail_id`, `todo.mail_id`/`note`, `note.position`); installed databases hold the
only copy of collected mail. A whole new table is different and allowed: it goes in
`Store.__init__`'s `executescript` as `CREATE TABLE IF NOT EXISTS`, which is how `log`
arrived and how `contact` and `money` did, and `LogStore` repeats the same statement so
whichever of the two opens the file first is fine. The window opens its own connection on the UI thread — sqlite connections
are not shareable across threads, and WAL is what lets the worker keep writing.

**A version printed from an attribute is a version that will read `?`.**
`selftest`'s `check_native` asks importlib.metadata for pywebview's version, because
pywebview exposes no `__version__` and `getattr(webview, '__version__', '?')` printed a
bare `?` that looks exactly like a broken bundle. That needs the `.dist-info`, which is
why the spec carries `copy_metadata('pywebview')`; nicegui's arrives free with
hooks-contrib's own hook.

**Any new console script needs `use_utf8()`** from `mail_assistant.console` as
the first line of `main()`. Windows gives a redirected stdout the ANSI codepage,
so Korean `print()` raises `UnicodeEncodeError` the moment anyone pipes output to
a file — which is exactly what you ask for when debugging.

**`Range.Value` has three shapes and only one is a tuple of rows.** COM returns a
bare scalar for a single-cell range and `None` for a single *empty* cell, so
`excel.first_column()` normalises all three. Reading the column directly worked
until a sheet held exactly one data row, and then raised `'NoneType' object is not
iterable` — or silently iterated the characters of a one-cell id. `append_missing()`
and `mail_rows()` both go through it. `MailAssistantTools.exe demo`, run twice, is
what exercises the append-to-existing path this lives on.

**Excel COM is late-bound only** (`Dispatch` / `DispatchEx`). Never introduce
`gencache.EnsureDispatch`: it writes generated modules into the install
directory, which a per-user frozen install cannot rely on.

**The installer stays per-user and unelevated.** `services.codex_command()`
resolves Codex with `shutil.which()` from the user's PATH, and npm's global
prefix lives in the user profile. An elevated install reports
"Codex CLI가 없습니다" with no obvious cause.

**Every call names its own `model_reasoning_effort`, because `--ignore-user-config`
means nobody else will.** The CLI's own `config.toml` is not read, so without the `-c`
each call inherits whatever the *model* defaults to — and the cache shows those differ
(astra and sol default `low`, terra and luna `medium`). A reader who picked 성능 높음
was silently getting shallower reasoning than one who picked 성능 보통, which makes the
설정 screen's words describe something other than what runs. `EFFORT_THINK` (medium) is
for the calls that read a raw mail for the first time — `analyze` above all, where a
misread relative date flows into the calendar and the Excel 일정 sheet — and
`EFFORT_READ` (low) for work over what `analyze` has already paid for (the briefing) or
a mechanical transform (번역). Only those two levels: every listed model supports both,
and anything higher risks the 240-second timeout, which is the retry path and therefore
a global backoff.

**추천 is a position in Codex's list, never a slug.** `recommended_slug()` takes the
median of what the cache offers, so it is recomputed whenever Codex changes what it
lists and cannot go stale — which is the same reason the list itself is read rather
than shipped. The median and not the middle *grade*: grades fold five models into three
bands and a week with only two models offered has no middle band at all, while a list
of one still has a median. It leans to the stronger side on an even split, because the
worst failure this app has is a wrong deadline and that is what a light model produces.
기본값 keeps its row and stays what an unset config means — a PC where Codex has never
run has no list to choose from — but it is no longer implied to be the best: its hint
now says out loud that the screen cannot tell you what ran.

**There are two engines, and `services.model_json()` is the only thing that knows.**
`config['engine']` is `'codex'` (also what a missing or unknown value means, so an install
from before the choice runs as it did) or `'claude'`, and `model_json()` hands the same
prefix, prompt, payload, schema, failure sentence and effort to `codex_json()` or
`claude_json()`. Every feature calls `model_json()`; nothing above it may branch on the
engine, or the next feature added will only work on one of them. Four things hold the
Claude side up, and each is a place it breaks quietly:

* **`--safe-mode` is the isolation, and `--bare` is not available.** Without it the user's
  own CLAUDE.md, plugins, SessionStart hooks and MCP servers ride into a mail analysis —
  a probe on the dev box had a Vercel plugin's hook output in the stream. `--bare` would
  do it too and refuses OAuth, which is the subscription login this app exists to use.
  `--tools ""` leaves only the `StructuredOutput` tool `--json-schema` adds, which is
  where the answer is read from (`result.structured_output`, never `result.result`, the
  text). `--system-prompt` replaces Claude Code's coding-agent prompt, which is what took
  the fixed cost per call from Codex's ~15,500 tokens to ~1,150.
* **`--no-session-persistence` is `--ephemeral`'s twin and for the same reason** — a
  transcript would put mail bodies under `~/.claude/projects`. The run's cwd is its own
  empty temp folder, so there is no project for a CLAUDE.md to be found in either way.
* **`claude_environment()` drops `ANTHROPIC_API_KEY`**, exactly as `codex_environment()`
  drops `OPENAI_API_KEY`: a key left by some other tool would bill that key instead of the
  account the user logged in with. `CLAUDE_CONFIG_DIR` must survive — it is where the
  login lives.
* **Claude 사용량 is remembered, never asked.** There is no app-server: the CLI reports quota
  only as the `rate_limit_event` line of a `--output-format stream-json` run (not `json`,
  which lacks it), so `claude_json()` keeps the last one in `CLAUDE_SEEN` — *before* judging
  the answer, because a run refused for quota is the reading the chip most needs — and
  `claude_usage()` hands it to `usage.claude_payload()`, which reshapes it into the Codex
  payload `snapshot()` already reads (`five_hour` → primary, `seven_day` → secondary,
  `utilization` is a fraction). Asking with a throwaway turn would spend the quota it
  measures, so before the first analysis of a run the chip draws nothing, and the 실행 card
  says when it will (`CLAUDE_USAGE_EMPTY`). A reading can sit for hours on a quiet day, so a
  window whose `resetsAt` has passed is drawn at 0% and open. `Meter`'s `mark`
  (`services.usage_mark()`) is what makes a fresh reading or an engine switch show at once
  instead of on `READ_SECONDS`, and a moved mark drops the old snapshot — Codex's 80% is
  not Claude's.

Models are per engine (`model` for Codex because that key came first, `claude_model` for
Claude) so switching back does not lose a choice. Claude's list is **aliases shipped in
`settings.CLAUDE_MODELS`** (opus/sonnet/haiku), and that is not a breach of 'read, never
shipped': the rule exists because Codex *slugs* go stale, and an alias by definition points
at the family's latest. `fable` is left off on purpose — the most expensive model is not
what reading dates out of a mail needs — and a saved one keeps its row via `model_rows()`.
The single `codex_slot()` still guards both engines; the name stayed because twenty
comments cite it. The tkinter fallback cannot choose the engine (FIELDS' `model` is
Codex's); it says which one runs.

**A deletion or a move answers with 되돌리기, not with a dialog in front of it.**
Every `delete_*`/`drop_room`/`delete` in `Store` returns what it removed — `keep_rows()`,
every column **and the rowid** — and `Store.restore()` puts it back. The rowid is the point:
every list ends `ORDER BY …, rowid`, so a row restored under a new one reappears somewhere it
never was. Three things hold restore up. sqlite hands the highest rowid out again, and the
worker collects while the toast is up, so a rowid taken meanwhile costs the row its place,
never the row (an INTEGER PRIMARY KEY gives up its `id` too, since that *is* the rowid). A row
already back — identical at its rowid — is skipped, so a second restore is a no-op. And only
`UNDO_TABLES` can be written back: `seen` especially, which a delete deliberately keeps. A mail
delete also keeps which memo was about it (`links`), and restore re-ties only a memo that is
still free-standing. A move keeps the value it overwrote (`handled_of()`, `todo_state_of()`, or
what the screen already held) and its undo writes it back.

The toast cannot carry a Python callable — `ui.notify` sends JSON — so `toast(..., undo=fn)`
puts `fn` in the process-wide `UNDO` book under a random key and draws Quasar's Notify itself
(`undo_script()`, every value through `json.dumps`), whose button emits `UNDO_EVENT` with the
key. `shell()` listens **once per page, on the layout**: no refresh deletes that, so the
'되돌렸어요' toast after the work still has its client. `take()` pops, so a double click
restores once, and the book outlives the button by `UNDO_GRACE`. Call `toast(undo=…)`
**before** `refresh()`, for the reason every `ui.notify` here is. The 일정 화면 rebuilds by
navigation, which would take a toast with it a third of a second later: `carry_undo()` puts it
in `app.storage.user` and `shell()` redraws it on the page that loads, from a once-timer
because `run_javascript` needs a connected client. Several mails still ask first — a ticked
list is easy to get wrong by a row, and a number in a toast is not where anyone checks which.
Checkboxes get no undo: pressing them again is the undo.

**Logging in is a process the screen watches, not a terminal it opens.** `login.Login`
is one per process (built in `build()`, like the meter) and runs the CLI's own login —
`claude auth login --claudeai` / `codex login` — through `services.login_process()` with
no window, stdin and stdout piped and **binary**. Four things hold it up. The pump reads
**chunks** (`read1`), not lines: a 'paste code here >' prompt ends without a newline, and a
line reader would sit on it until the timeout. What it prints is searched and dropped, never
logged — the URL carries this attempt's OAuth state. A second `start()` while one waits is
refused, because two tabs completing two logins is how an account ends up with the one
nobody meant. And `follow()` repaints only when `revision` moves: the code box lives inside
the refreshable, and a repaint for nothing costs what is being typed. `open_url()` refuses
anything but `https://` — it is the one place a string from a subprocess reaches
`webbrowser`. Nothing automated proves a real CLI completes a windowless login; README 45-3
is that coverage.

**'Not logged in', 'not installed' and 'broken' are three sentences.** `LoginNeeded` is
raised only when the CLI *talked about* logging in, and `EngineMissing` (its subclass) when
it is not there at all; a Codex that crashes on start is a plain `RuntimeError` and the card
draws 확인하지 못했어요 with the reason under it. Folding the third into the first sent a
reader with a broken install to a login that could not help — which is the wrong-cause
sentence `'로그인·사용량 한도·네트워크를 확인해 주세요'` already was. The worker catches
`LoginNeeded` on its own branch: it says the CLI's sentence, writes `services.note_trouble()`
for the header's **AI 로그인 필요** chip, and files **no** crash report (a PC that is not
logged in would post the same report every five minutes). `login_trouble(config)` answers
only for the engine chosen *now*, and any ready status clears it. `engine_status()` stays
outside `codex_slot()` for `codex_usage()`'s reason: it reads a login, spends no quota, and
must not read 확인 중 for the four minutes an analysis holds the slot.

**`DEFAULTS['engine']` is `''`, and that empty string is load-bearing.** It means 'never
chosen' — `engine_of()` still runs Codex for it — and it is the only state
`login.auto_engine()` may change: exactly one engine ready, picked on a start-up thread,
written through `merge_config()` (the same merge 저장 uses) and said in the 실행 log. A 저장
writes `engine` explicitly, so a person's choice is never second-guessed. Put a real default
back in `DEFAULTS` and the pick can never fire.

**`services.codex_json()` is the one `codex exec` this app makes.** Analysis (one mail
and a batch of them), 상담, the briefing, 초안 and 번역 differ in what they send, in how
hard they need the model to think and in what they say when it fails; the
sandbox flags, the `--model` splice, the one slot, the 240-second process timeout and
the rule that stdout is never persisted were four copies of the same twenty-five lines
and are now one. A new caller passes a prefix, a prompt, a payload, a schema and its
own Korean failure sentence — and nothing else, because everything else is the part
that must not drift.

**여러 통이 codex exec 한 번으로 간다, and that is the whole shape of the cost.**
`codex exec` charges about 15,500 input tokens before a single character of mail — the
CLI's own instructions and tool catalog — and `cached_input_tokens` is **0 on every
call**, including two identical ones back to back, because `--ephemeral` opens a new
thread each time and a prefix cache has nothing to attach to. Measured, not guessed: a
192-byte payload costs 15,495. For an ordinary 3,000자 mail that is 90% boilerplate, so
the only lever left is to divide it — five mails in one call measured 16,780 against
roughly 78,500 as five. `group_mails()` is that rule and `BATCH_MAILS`/`BATCH_CHARS`
(5 / 24,000자) keep one turn under 30,000 tokens, which is what keeps it inside the
240-second timeout. Three things hold it up. `mail_id` is the only thing joining an
answer to its mail, so `analyze_many()` drops an id the model invented rather than
guessing, and a mail simply **absent** from `results` is not a failure of the batch —
the worker gives it `retry_at=0` and it goes again *alone* on the next cycle.
`check_dates()` runs per entry for the same reason: one unparseable deadline must not
cost the other four. And `BATCH_PROMPT` says 독립적으로 out loud, because the one thing
this change can break is a mail borrowing the deadline of the mail beside it, which is
exactly the error that flows into the calendar and the Excel 일정 sheet.

**한 번이라도 실패한 메일은 혼자 간다.** `group_mails()` gives any row with
`attempts > 0` a group of its own, and that single rule is what makes a batch failure
self-healing: the five that failed together are retried one at a time, the culprit
keeps failing and the innocent four are analysed. Without it a batch failure would be
five mails carrying a failure none of them caused, and the give-up cap below would put
them all down together.

**A mail is put down after `MAX_ATTEMPTS`, but only once Codex is known to be working.**
There was no cap at all: `Store.failed()` counted `attempts` and nothing read it, the
backoff stopped growing at an hour, and a mail that could not finish inside 240 seconds
was re-analysed 24 times a day for ever at full price. The cap alone is the wrong fix —
an account that has run out of quota fails every mail in turn, and five hours later the
whole queue would be marked 포기. So the give-up needs both halves: the mail failed
**alone** (`len(group) == 1`, which `group_mails()` guarantees for anything that has
failed before) *and* `Store.analyzed_since(account, row['failed_at'])` — something else
was analysed successfully since this mail's last failure. `failed_at` is a column for
that comparison alone, and it is a strict `>`: a Windows clock ticks about every 15ms,
so two stamps written in the same instant are the *same string*, and `>` then declines
to give up — which is the safe direction of that error. A test cannot rely on real time
for it, and the one that tried failed only on the CI Windows leg; `GiveUpTests` writes
an explicitly older `failed_at`, which is also what the real sequence looks like, since
a backoff of five minutes to an hour separates a failure from the next attempt.
NO_RETRY and 다시 분석 are the way back in, exactly as they are for `Unanalyzable`.

`addCleanup` in that class is not a detail either: registered inside a
`with tempfile.TemporaryDirectory()` it runs *after* the block, so the folder is removed
while the connection is still open and Windows answers WinError 32 — which is how the
first attempt at this fix broke four tests instead of two. `workspace()` puts the
directory itself on `addCleanup` **before** any `Store`, so LIFO closes the connections
first. Both conditions are reproducible off Windows: freeze `core.now` to a constant for
the clock, and for the lock, wrap `tempfile.TemporaryDirectory.cleanup` and ask whether
any sqlite connection under that folder still answers `SELECT 1`.

**A body over `BODY_LIMIT` is clipped, and the clip is said in three places.**
20,000자 — about 11,000 tokens, and the value 번역 and 초안 already use. What makes
clipping safe is that nothing about it is silent: `CLIP_NOTE` goes on the front of the
prompt so a model that saw half a mail does not write '일정 없음' about the other half,
`parsed['clipped']` carries the *original* length into the database, and the 메일 상세
draws an amber band (`clipped_note()`) above the analysis with 실행 saying it too.
`parsed` keeps the **whole** body — only what is sent to Codex is cut — because 원문 is
drawn from that field and a reader told 'the analysis saw 20,000 of 72,013자' has to be
able to read the rest.

**`squeeze_body()` folds the whitespace, and only in the copy that is sent.**
`text_of_html()` carries the HTML source's own indentation out with the text, and on an
ordinary business mail that is over 60% of the characters. The tokens are the smaller
half of it: that whitespace was eating the `BODY_LIMIT` budget, so what got clipped was
real content. Blank runs collapse to one and each line is stripped; the gaps *inside* a
line are left alone, because that is where a plain-text mail draws its columns and
folding them loses which figure belongs to which. `prepare()` measures the clip against
the squeezed text, so a mail that is only long because of indentation is no longer
clipped at all — and `parsed['body']`, which 원문 draws, never sees any of this.

**A failure a retry cannot fix is `services.Unanalyzable`, and the worker puts that
mail down.** A mail whose raw bytes will not parse, and one with neither a body nor a
subject, are the two: the next cycle reads the same bytes. Before this they rose as
plain `RuntimeError`s, which is the branch that reports to Discord, pushes the *global*
`next_analysis` backoff to an hour and `break`s the loop — so one mail that could never
succeed stalled every other mail behind it, for ever, and posted a crash report each
time round (report.py's 30-minute de-duplication does not help: the backoff grows past
it; 6번째 시도 is what arrived). `Unanalyzable` gets its own branch —
`store.failed(id, str(exc), NO_RETRY)`, no report, no backoff, `continue` — and it is
the one failure whose message is stored on the mail, because it is ours rather than
Codex's output. `core.NO_RETRY` is a far-future `retry_at` and `Store.reset()` writing 0
over it is the way back in, which is what makes 다시 분석 the only thing that asks again.
`NO_SUBJECT` is named in core for this check alone: `parse_mail()` writes '(제목 없음)'
where a header was missing, so '제목이 없다' is not the same test as `not subject`.

**분석은 답변 초안을 쓰지 않는다, and a made one goes into `reply_draft`.** The
analysis's prompt now says `reply_draft는 항상 빈 문자열` while still judging
`reply_needed` and `reply_subject` — the review queue and the 검토 전 초안 card stand on
those two, not on the draft, so nothing downstream moved. A draft nobody asked for is a
draft written in a voice nobody chose, and it cost a slot the next mail's analysis
wanted. `Store.set_reply_draft()` writes the answer into the stored result's own
`reply_draft` rather than into `draft_edit`, because `review_queue()` reads that column
as '사람이 손댔다' and a draft nobody has read yet belongs in the queue. It *clears*
`draft_edit`, which is the one place in this app where text a person typed is thrown
away: the screens show `draft_edit or reply_draft`, so leaving an edit would store a
draft nobody could see. That is why the button reads 초안 새로 만들기 when the box is
not empty, and why nothing on a timer may ever call this.

**`DRAFT_TONES` and `DRAFT_WAYS` live in `services.py`, and the value is the
instruction.** The toggles in `webui.draft_maker()`, the comboboxes in `app.py` and the
prompt read one list, the way `core.STATES` and `STATE_SQL` are held together — a test
holds them equal. The first entry of each (기본, 메일에 맞춰) sends an *empty*
instruction rather than the word itself: '기본 말투로 쓰세요' is a constraint a model
invents a meaning for. A 방향 goes as a whole sentence (`DRAFT_WAY_ASKS`) because '거절'
alone reads as what the mail is about rather than as what the reply should do.

**번역 is on demand, and `looks_foreign()` only chooses which tab opens.** The Korean
of a foreign mail is a second Codex run on the same single slot, so it is not in
`analyze()`: doing it for every collected mail doubles what that slot has to get
through before anything is on screen at all. The button is offered on every mail and
drawn `outline` rather than `flat` when `core.looks_foreign()` says the body is
somebody else's language — a letters-only ratio, so a 수주 mail of part numbers and
prices is still Korean, and so is a Korean mail with an English thread quoted under
it. Nothing is *claimed* from that guess: no banner says 한국어가 아닙니다, because it
would be wrong about exactly those two. The answer is kept on the mail (`translated`,
`translated_from`) because it costs a Codex run to make again, and a body over
`TRANSLATE_LIMIT` is refused rather than clipped — half a mail translated is worse
than none, since nothing on screen could say which half. 원문 and 한글 번역 are two
elements whose visibility is swapped, never a `refresh()`: the figures are in the
original, and the reader's place in it is what a rebuild would cost.

**Mail content must not leave the machine except to Codex.** `services.analyze()`
deliberately discards Codex stdout/stderr on failure, `report.py` scrubs
passwords and masks addresses, and crash reports carry only the traceback, time,
PC name and version. Keep new error paths to that standard.

## What can be verified where

Linux runs the whole test suite: every Windows API is faked with
`patch.dict('sys.modules', ...)`, and the update client's pure parts are
importable off Windows (hence `getattr(subprocess, 'DETACHED_PROCESS', 0)`).

The CI Windows legs are the *only* place real pywin32 and real jsonschema 4.x
are imported — the dev box has jsonschema 3.2, a different package layout.
`MailAssistantTools.exe selftest` runs in CI after freezing and is what proves
`win32comext` and the jsonschema metaschema data files survived bundling. Keep
new lazy imports listed there.

Nothing automated covers Excel COM: no runner has Office. The acceptance list in
`README.md` is the only coverage, and `MailAssistantTools.exe demo` is the
cheapest way to exercise it. Run it *twice*: the second run is the one that appends
to an existing sheet, which is where `first_column()` earns its keep.

The web screens are covered two ways. Their shaping is plain functions with unit
tests (`tests/test_webui.py`) — including the chart option dicts (`bar_option`,
`recent_option`, `trend_option`) and the `tag_cell` slot templates, which is why those
stay pure and nicegui-free — and `packaging/shoot.ps1` renders a page with headless
Edge so layout can be looked at without a person at the machine — which is how the
squeezed table columns, the centred 원문 panel and the overflowing trend bars were
all found. What no test covers is clicking: typing in the search box, moving a kanban
card, sending a chat turn.

## Style

Korean for anything a user reads, English for docstrings and comments — and the
Korean a user reads is **해요체**, never 격식체 and never a bare `~하세요` (see the
invariant above; `tests/test_copy.py` holds it). What Codex reads is the exception:
prompts keep their imperative because there the mood is the instruction. A `.ps1`
carrying Korean needs a UTF-8 BOM (see the invariant above) — that applies to
throwaway scripts too, which is a mistake easy to repeat.
New CSS spends the tokens rather than a figure: `--r-*` for a radius, `--dur-*` with
`--ease` for a transition, `--press`/`--disabled` for the two states. A literal in
either fails a test.
Docstrings are one line and say *why*, not what. Stdlib only unless there is no
alternative — `report.py` and `update.py` both do HTTP with `urllib` rather than
add a dependency. Background work never disturbs the app: it runs on a daemon
thread and swallows its own exceptions. New tkinter work reuses
`App.background(name, work, done)` in `app.py`, which returns results through the
`Hub` subscription and `poll()` dispatch; new web work puts its blocking calls
through `nicegui.run.io_bound` so the event loop keeps serving. Screen arithmetic belongs in
`overview.py` and the other pure modules (`rules`, `calendar_sheet`, `dashboard`)
so the tests can cover it off Windows — `app.py` itself is not importable there.

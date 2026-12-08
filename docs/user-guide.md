# User guide

Visual Task Factory measures how accurately vision models read charts,
invoices and diagrams. You connect your models, build a set of test images
whose correct answers are known, run every model on the set, and see where
each one is right and wrong.

This guide covers the console at `/console`. Your administrator gives you the
address and an invitation.

## 1. Join your organisation

You get an invitation by email, or as a link from your administrator. Open it,
enter your name and a password of at least 10 characters, and you are in. The
link works once and expires after 7 days; ask for a new one if it has expired.

Forgot your password? Ask an administrator for a reset link (it works once,
for 24 hours). Setting a new password signs you out on every other browser.

## 2. Roles: who can do what

| Role | Can |
|---|---|
| Viewer | See connections, task sets, runs and results; download results |
| Member | Everything a viewer can, plus build task sets, test connections, and start, stop and resume runs |
| Admin | Everything a member can, plus add and remove model connections, invite and remove people, create API tokens, and read the audit log |
| Owner | Everything an admin can, plus make or remove admins and owners, rename or delete the organisation |

Your organisation's data is separate from every other organisation's. You can
belong to several organisations and switch between them under **Account**.

## 3. Connect a model (admins)

**Model connections > Add connection.** You need:

- **Endpoint**: an OpenAI-compatible address, such as
  `https://api.openai.com/v1` or your own gateway. `/v1` is added if missing.
- **Model**: the model's name at that endpoint.
- **API key**: stored encrypted. After saving, only its last four characters
  are ever shown again.
- **Prices** (optional): per million input and output tokens, so runs can show
  an estimated cost.

Then press **Test**. The server asks the model one task with a known answer
and tells you whether it answered, and whether correctly. A wrong answer still
means the connection works.

The server refuses endpoints on its own network (such as `localhost` or
private addresses) unless your administrator has allowed them.

## 4. Build a task set (members)

**Task sets > New task set.** Choose:

- **Image families**: bar, line and pie charts; invoices; shape scenes and
  graphs; data tables. Optionally narrow to particular question types.
- **Tasks per family**: up to 500.
- **Difficulty**: *standard*, or *hard* for models that score near 100% on
  standard.
- **Seed** (optional): the same seed, settings and generator version always
  produce exactly the same tasks, so a set can be rebuilt and compared later.

**Sweeps.** To see exactly *where* a model starts to fail, choose a sweep
under **Kind of set** instead of a mixed set. A sweep steps one setting through
fixed levels, for example invoice blur at 0, 0.6, 1.2 and 1.5, and draws every
base task once at each level. For settings that only change how the image looks
(blur, noise, tilt, font size, bar label angle, value labels, table rules) the tasks at
every level are the same invoice or chart with the same question, so accuracy
is compared on identical content. For settings that change the content (number
of bars, line items, shapes, graph nodes, table rows) each level has different tasks.
*Tasks per family* becomes the number of base tasks: 50 base tasks at 4 levels
make 200 tasks.

The server draws every task and checks it five ways before saving it. A task
that fails any check is discarded and never shown to a model. Building takes
from seconds to a few minutes. Open a set to look through its tasks: each one
shows the image, the question and the correct answer.

## 5. Run an evaluation (members)

**Runs > New run**: choose a ready task set and one or more connections. Before
you start you see an estimate of the requests, tokens and (with prices) cost.
You can set a **token budget**: the run stops by itself when it is reached.

Two more settings:

- **Asks per task** (1 to 5): ask each task several times. The run page then
  shows how consistent each model is: how many tasks it got right every time,
  most times and at least once, and how often it gave the same answer. Requests
  and cost grow with the number of asks.
- **Temperature**: 0 (the default) makes most models answer as repeatably as
  they can. To see how much a model's answers vary, choose a higher value or
  the provider's default together with several asks. Some models ignore it.

The run works in the background. You can close the browser. Its page shows
progress, and you can:

- **Cancel** it: replies so far are kept.
- **Resume** a cancelled, failed or budget-stopped run: only the missing
  requests are made.
- **Retry failed requests**: if a provider had an outage, ask just those again.

A request that still fails after retries is recorded and counted as wrong, so
an unreliable model is not flattered.

## 6. Read the results

A finished run shows:

- accuracy per model, overall and per image family;
- accuracy per question type;
- how accuracy changes with each difficulty setting (for example tilt, blur or
  number of rows), which shows *where* a model starts to fail;
- every task with each model's reply, the correct answer and the grade. Filter
  by model, family or right and wrong.

A run on a sweep set also shows **accuracy at each level**. For sweeps on
identical content it compares each level with the first, task by task: how many
tasks got worse and how many got better, and whether that change is real or
could be chance (an exact McNemar test).

**How sure are the numbers?** Each accuracy comes with a range, its 95%
confidence interval: for example "75% (range 70–80%)" for 226 right out of 300.
The fewer tasks, the wider the range. In the charts it is the thin line on each
bar. If two models' ranges overlap, the run does not show which one is better:
build a bigger task set before drawing conclusions.

Every reply is graded by code against the value the image was drawn from; no
model or person judges the answers. **Download CSV** exports every reply.

Results are only comparable between runs that used the same task set (or the
same seed and settings) and the same grader version, which each run records.

## 7. Schedules and webhooks

**Schedules** (members): run a task set on your models every hour, day or
week, at a time in UTC. Each run can be checked: a **minimum accuracy** per
model, and the **largest drop** allowed from the schedule's previous completed
run, compared task by task. A run's page shows its checks. If a run is still
going when the next is due, or your organisation is at a limit, that start is
skipped and the schedule shows why. **Run now** starts one at once without
changing the times.

**Webhooks** (admins): your systems, or a chat channel, are told when a run
finishes, when a scheduled run fails its checks, and when a task set is built.
Choose *Slack* for a one-line message to a Slack incoming webhook, or *JSON* for
the whole event. The address must use `https://`; after saving, only its start
is shown, because the rest can be a secret. Each request is signed with a secret
shown once when you add the webhook: the console shows how to check it.
**Send test** tries it at once. A delivery that fails is tried again over about
8 hours; the last 50 deliveries are listed with their result.

## 8. Usage and limits

**Usage** (admins) shows what your organisation used, per month and per day
(UTC): model requests (failed ones included, since they were sent), input and
output tokens, and tasks built into task sets. A request asked again after a
failure counts again; a run resumed after a restart does not count what it had
already recorded. Download any month as CSV. Totals stay after old runs are
deleted.

To keep the service fair for everyone, each organisation has limits, set by
your administrator. The defaults are: 3 runs going at once, 20,000 model
requests per 24 hours, 50 new task sets per 24 hours and 600 API calls per
minute, 20 schedules and 10 webhooks. Going over one shows a message saying which, and when you can carry on.

## 9. Security: sessions, single sign-on, reviews

**Your account > Where you are signed in** lists every browser signed in to
your account. Sign out any you do not recognise, or all the others at once.

Under **Security** (admins can see it, owners change it):

- **Session policy**: sign people out after a period without activity, and
  limit how long a session lasts. It applies at once, to everyone in this
  organisation.
- **Single sign-on**: see below.

Admins also have, for reviews and incidents:

- **Members > Sign out**: ends that member's sessions in this organisation.
- **Members > Access review (CSV)**: everyone with access and every API
  token, with roles and last activity.
- **Audit log > Export**: the log for a date range, as CSV or JSON lines.

### Single sign-on (owners)

**Single sign-on** connects your organisation to your identity provider: any
OpenID Connect provider, such as Okta, Microsoft Entra ID, Google Workspace or
Keycloak.

1. In your provider, register a web application using the *redirect address*
   shown on the page, with the `openid`, `email` and `profile` scopes.
2. Enter the provider's *issuer*, the application's *client ID* and *client
   secret*, and your email domains. Only addresses in those domains can sign
   in through the provider.
3. Optionally, **add new people automatically**: anyone your provider signs
   in with one of your domains joins as a viewer or member. Otherwise, invite
   people as usual; they can then sign in either way.
4. Try it from a private window: **Sign in with single sign-on** on the
   sign-in page, with your work email, or the organisation's *sign-in link*.
5. Optionally, **require single sign-on**: members, viewers and admins can
   then only sign in through the provider. Owners can still use their
   password, in case the provider breaks.

A browser signed in through single sign-on works in this organisation only. To
work in another organisation, sign out and sign in again there.

## 10. API tokens (admins)

For scripts and CI pipelines: **API tokens > New token**, with a name and a
role. The token is shown once; store it in your CI's secrets. See the
[API guide](api.md).

## 11. Leaving, and deleting your data

- An admin can remove a member; their sign-ins to that organisation end at once.
- An owner can delete the whole organisation under **Account**, typing its
  name to confirm. This deletes all its runs, replies, task sets, connections
  and keys, tokens and audit log, and the accounts of members in no other
  organisation. It cannot be undone: download what you need first.

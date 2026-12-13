# 6. Interview questions

Answers describe the project as it is now. Say "planned" for anything marked so.

## Introducing the project

**Tell me about Nexus AI.**
It is a private workspace that joins documents, learning, money and work. You upload a
file, it extracts the text, proposes records, and you approve them. The backend is
FastAPI with PostgreSQL and the frontend is React. Today the features are rule-based.
The foundation for local AI exists, with consent, limits and safe failure, and is
tested with mocked replies. A local model has been tried on its own and is not connected yet.

**Is it really AI?**
Not yet in the language-model sense. OCR uses a neural network, but summaries and "Ask
Nexus" are rules. They are free and predictable, and are meant to remain as the
fallback when a model is unavailable.

**What was the hardest part?**
Making background work survive a restart. Extraction used to run in memory, so a
restart left imports stuck. It now uses a PostgreSQL queue with leases. This was checked
by simulating a dead worker, restarting the server and watching the import finish.

## Fundamentals

**What is the difference between authentication and authorisation?**
Authentication checks who you are, with a password and then a JWT. Authorisation checks
what you may access, with `user_id` in the queries.

**Why hash passwords with Argon2 and not SHA-256?**
SHA-256 is designed to be fast, so an attacker with a stolen database can try enormous
numbers of guesses. Argon2 is deliberately slow and needs memory, which makes each guess
expensive. Each password has its own random salt, so equal passwords have different hashes.

**What is in your JWT, and is it encrypted?**
The user id and an expiry time. It is signed, not encrypted, so it must not hold secrets.

**What is a database transaction?**
A group of changes that all happen or none happen. An import and its queued job are
saved in one transaction, so a crash cannot leave an import that nobody will process.

**What is a race condition? Give one from your project.**
When the result depends on timing. Two quick clicks on "approve" could both see "not
approved" and create every transaction twice. The batch row is now locked, so the second
request waits and then sees that it is done.

**What does idempotent mean?**
Doing something twice has the same effect as doing it once. Uploading the same file
again returns the existing record instead of making a copy.

## Why this technology

**Why PostgreSQL as a queue, not Redis or RabbitMQ?**
The budget is zero and the load is small. PostgreSQL is already there, and `SKIP LOCKED`
makes it a correct queue. The job and the data it belongs to also commit together, which
is hard with a separate queue. At thousands of jobs a second I would reconsider.

**Why not Celery?**
It needs a broker and usually a separate worker process, which means more to host. This
queue is about 240 lines and does only what is needed. The trade-off is owning and
testing that code.

**Why FastAPI over Django or Flask?**
The project is a JSON API. FastAPI gives validation and documentation from type hints.
Django's admin and templates would go unused, and Flask would need extra libraries.

**Why not LangChain?**
There are two HTTP calls. Writing them directly guarantees that proxies and redirects are
off and the address is local. A framework would hide exactly what must be controlled.

**Why Ollama instead of a cloud API?**
Privacy and cost. These are bank statements and personal notes. The free cloud tier that
was considered allowed content to be used to improve products. The price is a smaller,
slower model that works only on one PC.

## Architecture and design

**Why a monolith?**
One developer, one database, small load. Microservices solve team and scaling problems
this project does not have, and add network failures. The code is split by module, so a
part could be separated later.

**How do you stop one user seeing another's data?**
The user comes from the verified token, never from the request body. Queries filter by that
id, and other people's records return 404. Tests try access as a second user. A
stronger option is PostgreSQL row-level security, which would protect against a forgotten
filter. It has not been added.

**Why must a person approve imports?**
OCR and parsing are imperfect. A wrong amount saved silently is worse than one more click.

**Why return 202 for an import?**
202 means "accepted, not finished". OCR may take minutes, so the browser gets an id at
once and asks for the status.

**How would you scale this?**
Measure first. Then move workers to their own process. They already coordinate through the
database, but the wake-up signal is in memory, so separate processes would need something
like PostgreSQL `LISTEN/NOTIFY`. Uploaded files would move to shared storage. Analytics
would be calculated in SQL instead of loading rows into Python.

## Scenarios and debugging

**The server crashes in the middle of OCR. What happens?**
The worker stops renewing its lease, which ends within three minutes. The restarted server
finds the job and runs it again. After two interrupted attempts it is marked failed with a
clear message, so a file that always crashes the server cannot do so forever.

**What if the first worker was only frozen and finishes later?**
Each claim creates a new random token. Finishing the job requires the current token, so the
late worker cannot mark it done. This is called fencing.

**Do you guarantee that a job runs exactly once?**
No. A process can die after the work but before recording it. The queue prevents two
healthy workers from holding a job together, and the work is safe to repeat.

**Users report that income appears as expenses. How did you fix it?**
The cause was a statement with one signed amount column. The parser used the absolute value
and guessed the direction from words, so −450 for groceries became income. Now, if a file has
any negative amount, the sign decides. A regression test keeps it fixed.

**Coca-Cola was filed under Transport. Why?**
The code looked for "ola" anywhere in the text, and "cola" contains it. Short keywords must
now match a whole word. Long ones may start a word, so `AMAZONPAY` still matches.

**An attacker tries thousands of passwords. What happens?**
After 10 failures an account, and after 30 an address, gets a 429 until the 15-minute window
ends. The response says how long to wait.

**They send a different `X-Forwarded-For` each time.**
It is ignored. Only the socket address, or one header that the hosting proxy overwrites, is
used. The original setup did trust it, and this was found while adding limits.

**Can your lockout be abused?**
Yes. Someone can fail on purpose to block a person for up to 15 minutes. That was accepted
over unlimited guessing. Better answers are a second factor or a trusted-device cookie.

**A 1 MB Excel file makes the server run out of memory. Why?**
XLSX is a zip archive, so a small file can expand hugely. The declared sizes are added up
before opening it. Rows are limited too, because a tiny sheet can declare a million empty ones.

**Everything is suddenly slow or failing. Where do you look first?**
`/health` shows whether the process runs, and `/health/ready` whether it reaches the database.
Then the server log, which names failed jobs by id and kind. If only imports wait, I look at
`background_jobs`: status, attempts and lease time show what is stuck.

**Why do tests use a real database?**
The important behaviour is in PostgreSQL: row locks, `SKIP LOCKED`, `ON CONFLICT`. A fake
would only test my assumptions.

## AI, RAG and language models

**What is a hallucination and how do you handle it?**
A fluent answer that is false. A model predicts likely text, not verified facts. The output's
structure is validated, facts are checked in code where possible, the model cannot change
data, and money is calculated in Python. Grounding answers in documents is planned.

**What is structured output? Does it guarantee correctness?**
The model is restricted to a JSON schema, and Pydantic validates the reply again. That checks
shape, not truth. In the connection test, 41 is valid JSON but the wrong sum, so it is checked.

**Which model did you choose, and why?**
`qwen3:4b-instruct`. My graphics card has 4 GB, which rules out large models. Among small ones I
compared download size, license and published scores for following instructions, because my code needs
replies in a fixed structure. It ran at 19 tokens a second, with a third of it in normal RAM.

**Give a real example of a hallucination you saw.**
In the first test the note said Meera would fix a server. I also asked for the manager's name, which
was not there, and allowed "null". The model answered "Meera". The JSON was perfectly valid. It
showed me that validating structure is not enough.

**Why temperature 0?**
For extraction I want the most likely answer and repeatable behaviour. Creative writing would
use a higher value.

**What is prompt injection? Have you solved it?**
Text in a document that tries to give the model orders. It is not a solved problem, because
instructions and data share one channel. Random markers separate the data and, more
importantly, the damage is limited: no tools, fixed output, no automatic changes. The real
model once repeated planted text beside an unrelated quote, so code now checks that they match.

**How do you know nothing goes to the cloud?**
The address must be on this computer, proxies and redirects are off, and cloud models offered
through Ollama are refused before sending. Tests cover each case, including a local proxy
that must receive nothing.

**What if the model is down?**
The feature stops with a message. There is no fallback provider. Everything else works.

**Explain RAG, using your project.**
Retrieval-augmented generation finds relevant text first, then asks the model to answer from it.
Nexus splits documents into passages, combines word and meaning search, sends the best five
passages to a local model, and shows each fact with its page and quote. On 34 new answerable
questions about made-up documents, 29 were answered correctly. That is a small test, not a promise.

**How do you stop it making things up?**
I cannot stop the model, so I check its output. Every fact must include a quote, and code
searches for that quote in the passage. Numbers, names and subject must also match. Facts that fail are hidden. This proves
the quote is real, not that the model understood it, so the quote is always shown.

**Why combine word search and vectors?**
Words are better for names and codes, vectors for different wording. Their scores have different
scales, so I add points by position instead. That is reciprocal rank fusion.

**How did you choose the passage size?**
1,200 characters with about 150 repeated is a starting point, not a measured best. Five passages
fit the model's 4,096-token window in English. I would change it after measuring.

**How do page numbers stay correct?**
A passage never crosses a page, and markers are accepted only in order. Otherwise a document
containing the text "Page 9" could shift every number after it.

**RAG or fine-tuning?**
Fine-tuning teaches style or a skill, not reliable facts, and must be repeated when data
changes. With RAG a new document is searchable at once, can show its source and can be deleted.

**What is an embedding?**
A list of numbers placed so that similar meanings are close. I compare them by cosine distance,
based on the angle between two vectors.

**Why pgvector and not a vector database?**
One database, the same ownership filter and the same deletes. For one person's documents an
exact search should be fast enough. That will be measured before adding an index.

**How do you know your tests are useful?**
I broke seven safeguards on purpose, such as the owner filter and the quote check. Each time at
least one test failed.

**How will you measure RAG quality?** *(planned)*
Each half separately. Retrieval: is the right passage in the top five? Answers: are they
supported by that passage, and does it decline when the answer is absent?

**How do you summarise a document that does not fit in the model's window?**
Map-reduce. I split it into parts, ask for short facts from each, let code find the sentence that supports each fact, and then
choose the most important. The model chooses by number, so it cannot rewrite a checked fact. *(Scored once: 100 of 100 points were supported, and 68 of 90 important points were included.)*

**What changed when you replaced the fake model with a real one?**
My tests passed, but the real model copied whole pages as quotes and put three amounts in one item. I stopped asking it to copy.
It now names the fact, and code finds the supporting sentence. Copying is exact work, so it belongs in code. Fake replies test my
code; only a real run tests my assumptions about the model.

**Your model missed deadlines. Why did you not just improve the prompt?**
A prompt makes a miss less likely, not impossible. A written date is easy for code to find, so code now checks for deadlines the model
left out. On four held-back made-up documents, read twice, short summaries went from 6 to 16 of 16 deadlines. The sets are small and I wrote them
myself, so I call this a repair check, not an accuracy score.

**Why keep some test documents back?**
If I test on the documents I used for fixing, I only show that I fixed those. I wrote both sets first, froze the code, and then ran the second set.

**Can the order of JSON fields matter?**
Yes. A model writes from left to right, so each field can only use what came before. Ollama filled my fields in alphabetical order, so
"about" was written before the value it should describe. Renaming it to `value_purpose` fixed the empty descriptions.

**Why not let the model read dates itself?**
Models are confident about unclear dates. The model points to the text and Python reads it. 03/04/2027 has two meanings, so
my code stores no date and asks the person. A missed deadline costs more than one extra click.

**When did you decide not to use AI?**
For comparing two documents. Finding that ₹18,000 became ₹21,000 is an exact task, so plain code does it, the same way every time.
AI only explains the change, and its explanation is checked.

**Why do AI results start as suggestions?**
The model can be wrong, and a wrong tag or deadline that looks like my own data is worse than none. Nothing becomes part of a
document until the person accepts it, and later runs respect those choices.

**What is text shaping?**
Choosing and placing letter shapes by their neighbours. In Hindi, some vowel signs are drawn before the letter they follow.
A font alone is not enough, so my PDF export uses HarfBuzz for this.

## Difficult questions

**What are the weaknesses of your project?**
Tokens in `localStorage`, exact-phrase search outside documents, duplicate quiz questions, English-only OCR,
uploads lost when the free host restarts, and no measured accuracy.

**Your confidence score says 0.95. Is it right 95% of the time?**
No. It is a rule-based score that guides review. To call it a probability I would need
labelled data and calibration.

**Why is AI unavailable on the live website?**
The free server has too little memory for a useful model, and connecting it to my PC would
expose my PC. So AI is refused there and everything else works.

**Your summaries show a quote for every point. So they are correct?**
No. The quote is real and about the same thing, but the point can still misread it, and the summary can miss what matters.
Code can check the first part. Only a person comparing it with the document can judge the rest.

**Tell me about a safety check that did nothing.**
My check that a statement is about its quote worked in English. In Hindi it passed almost anything, because Python does not count
Hindi vowel signs as letters and the words fell apart. I found it while reusing the code, not from a failing test.

**How did you use AI tools to build this?**
Answer truthfully. Claude Code helped write and test the code; you set the requirements,
limits and approvals. Expect to explain any part, which is what this handbook is for.

**Tell me about a time your AI did badly.**
My first real test answered 11 of 47 questions. Search was finding the right passages, so the
fault was in the prompt. My first idea, the order of the answer fields, was wrong. Testing one
change at a time showed that the question had to come after the documents. That gave 41 of 47.

**Why did you write a second question set?**
I used the first set to choose the repair, so a good score on it proves little. The second set was
fixed before the model saw it, with a target decided in advance. It scored 29 of 34.

**A system declines every unanswerable question. Is it good?**
Not necessarily. Mine scored 14 of 14 while refusing almost everything. Declining only
means something beside the score for questions that do have answers.

**Your test passed. How do you know the repair worked?**
At first I did not. All 12 new questions about missing names were declined by the model itself, so my check had
done nothing. I repeated the original question 30 times. The model made the mistake twice
and the check hid it both times.

**Did your quality test pass?**
Not completely. Most targets were met, but three were missed: deadlines 12 of 14, useful tags 11 of 21, and two items
from a planted instruction were shown. I had fixed the targets before the run, so I reported the misses. I locked new documents, repaired
the code and tested once more. All targets were met, one of them exactly, so I call it a good sign and not proof.

**Tell me about a fix that caused a new fault.**
I added a rule so that deadlines are never missed. It found all 11 real ones in the scored test. It also called the day a library
building closes a deadline, although the model had rightly called it a date. Finding more usually costs some correctness,
so both must be measured.

**How do you protect the model from instructions hidden in a document?**
Code cuts sentences that speak to an AI before the model reads them, so it cannot obey them. It works only for wording the rules know.
I tried new wordings afterwards and most got through. So the real protection is that the AI can only suggest: the owner sees the source
and decides.

**Did you try to let the AI detect the attack?**
Yes. The small model changed its answer when I shuffled the sentences, and it flagged normal advice. A check that depends on the order of
its input is not a check, so I did not use it.

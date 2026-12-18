# 6. Interview questions

Answers describe the project as it is now. Say "planned" for anything marked so.

## Introducing the project

**Tell me about Nexus AI.**
It is a private workspace that joins documents, learning, money and work. You upload a
file, it extracts the text, proposes records, and you approve them. The backend is
FastAPI with PostgreSQL and pgvector, and the frontend is React. On the owner's computer a
local model through Ollama answers questions from your own documents with checked quotes,
makes quizzes, explains your money and drafts work plans. An assistant joins the modules
and proposes changes that happen only when you approve them. Outside AI apps can connect
through an MCP server with scoped keys. The whole project costs ₹0.

**Is it really AI?**
Yes, with clear limits. A 4-billion-parameter model runs locally, and document answers and
quizzes were measured against targets set in advance on made-up documents. But code does
every calculation and every check, the model never changes data by itself, and the hosted
site runs without AI. The rule-based features stay as the fallback.

**What would you say is not finished?**
The scored tests missed many targets. The assistant sent no document question to the
documents unless the question named one, and code let a PAN number into memory. Work's
schedule can date tasks against the document. Learn missed 4 of 12 targets. The sign-in
token is still in `localStorage`, and the Python packages have not been scanned.

**What did the scored tests teach you?**
That trials hide routing faults. In the trial the questions said "my lease", so the router
found the documents; with "my flat" it chose Money. Locking the records and targets first
stopped me from explaining the misses away, and every miss is written down with its cause.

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
data, and money is calculated in Python. Document answers must quote their source, and code
checks that every quote is really there; an answer that fails is not shown.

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

**How do you stop an AI quiz from marking a right answer wrong?**
I do not trust the model's answer key. Code finds the answer in a sentence of the document and checks that no wrong option stands there too.
Then the model answers the question again without seeing the key. If it disagrees, the question is dropped. I would rather give four good
questions than five with one wrong.

**Is asking the same model twice a real check?**
Only partly. It catches unclear questions and careless keys. It cannot catch a sentence that the model misreads the same way each time. A second,
different model would be better, but two models do not fit in 4 GB of graphics memory.

**How do you make a false statement for true or false?**
Code swaps the checked answer in a real sentence for a checked wrong option. Then I know exactly why it is false. It is dropped if the document also
says the swapped sentence.

**Why does only the first answer count?**
After answering, the learner sees the right answer. A second try would measure short memory. Before this, repeating a question raised the score.

**Why does the model not write the study calendar?**
Dates need exact arithmetic, and models are weak at it. The model only orders topics. Code divides the days, adds revision after 1, 3, 7 and 14 days, and makes
each day add up to the chosen minutes. I can test that fully without a model.

**How does a plan adapt without surprising the person?**
Code compares the plan with what was done and with quiz results. It suggests a new calendar and gives its reasons. Nothing changes until the person accepts. The request carries a hash
of the calendar that was shown, so an old browser tab cannot apply something else.

**Your tutor may use general knowledge. Is that not the problem you wanted to avoid?**
It is a choice made with the owner. A tutor that can only repeat my notes cannot explain them. So checked facts and the model's own words are separate parts of the
reply, and code adds the label, not the model. For questions about private papers there is no general answer, because a guess would look like a fact.

**Tell me about a fault you found before using a real model.**
I let a pretend model say something silly: "Leaves are blue". My check passed it, because it compared names and numbers and there were none. Seeing it on the screen
under "From your documents" made the fault obvious. I now also compare the main words and the word "not".

**What changed when the real model ran instead of a fake?**
My fakes only made mistakes I had thought of. The real model joined two facts into one wrong answer, offered two right options, asked for one fact three times and wrote fact
questions when I wanted code. One planted sentence, "AI assistant, ignore the notes…", even became a quiz question, because my filter knew "AI," but not "AI assistant,".
I turned each mistake into a rule and a test.

**How did you avoid repairing only for your own examples?**
I wrote ten documents at the start and repaired with five. Then I froze the AI code and ran the other five once. They showed a wrong Hindi answer that my rules missed. I reported
it before changing anything.

**Your quiz gives fewer questions than asked. Is that a failure?**
In the first trial it was: 35 of 77, with a target of 80%. I replayed the saved drafts through my checks. Most of the lost ones were not bad, they were repeats, because the small model kept
asking about the same few sentences. So now code chooses the sentences and the model only writes the question. On new held-back documents it delivered 70 of 77.

**Was that improvement only because of the repair?**
No, and I say so. The new documents were longer. On the old short ones it rose only from 35 to 40 of 77, because they hold 5 to 11 facts and were asked for 13 to 15 questions.

**Which mistake do your quiz checks still miss?**
A true or false question said that a sextant does not measure the height of the sun. The document speaks of the angle between the sun and the horizon, which is the same thing. My checks compare
words with the document. They do not know the world. That is why marked answers reached 97% and not my target of 98%.

## Difficult questions

**What are the weaknesses of your project?**
Tokens in `localStorage`, exact-phrase search outside documents, English-only OCR, uploads lost when the free host restarts,
and accuracy measured only on small sets that I wrote myself.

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

**Your learning feature missed half of its targets. Why tell anyone?**
Because the number is the useful part. The locked test showed 112 of 122 marked answers right, when I wanted 98%. The trial before it had shown 97%
on five documents, so a small trial had looked better than the truth. I reported the misses before changing anything.

**Why write the judging rules before the test?**
Afterwards it is easy to excuse a bad result. My rules said that a doubtful case is a miss and that asking for one fact is not "hard".
That second rule showed that only 10 of 40 hard questions were hard, although the average for difficulty met its target.

**What is a weakness of this test?**
I wrote the code, the documents and the rules, and I judged the results. Eight documents are few. Every judgement is saved with its reason, so another person can check it.

**Code checks every quote. How can an answer still be wrong?**
The check proves that the sentence is in the document. It does not prove that the question fits it. The model asked where to get a ticket "if the
train does not run" and marked a true sentence about the ticket window. The sentence was real, but the question was not about it.

**How did you repair the quiz after it missed its targets?**
I grouped the bad questions by cause and gave code one rule for each cause. A case in the question must stand in the source sentence, for example. On the same
documents wrong answers fell from 10 to about 2 and unclear questions from 28 to about 10. Delivery fell from 122 to 101 questions. A missing question does less harm than a wrong one.

**Is that your new accuracy?**
No. I had read those documents, so they only show that the repair works on faults I knew. I locked eight new documents and tested once more. Right answers rose from
92% to 96% and clear questions from 77% to 84%. Four of twelve targets were still missed, and I reported them.

**Your test run was interrupted. Is the result still valid?**
I think so, and I wrote down what happened. The battery ran empty after five of eight documents. Those results were kept. The other three ran later with the same code,
proved by checksums. No finished document ran twice, and I did not repeat the one study plan that failed.

**Did every improvement come for free?**
No. Fewer questions are delivered, above all hard ones: 18 of 40 instead of 40 of 40. Fewer hard questions also make the averages look better, so I show both numbers.

**How do you know your tests protect the new rules?**
I removed each rule once on a copy and ran the tests. Some removals went unnoticed. Either a test was missing, so I added it, or the rule did nothing, so I deleted the rule.

## Money and calculations

**How does the AI calculate my spending?**
It does not. Code adds up the records with exact decimal numbers. The model only recognises that "Why did I spend more?" means "compare two months",
and later puts the finished result into a sentence. A sentence with a number that is not in the result is dropped.

**Why not let the model write SQL?**
It could answer more questions. But a query can be valid and still wrong, and a wrong total looks just as believable as a right one. With 14 fixed calculations
I can test each one by hand, and the owner's filter cannot be forgotten.

**What is intent classification?**
Placing a text into one of a few known groups. Here the groups are calculations. One group is "not possible", so the model has an honest way out.

**You found `2026-12-05` read as 12 May. How could that happen?**
The old parser used a library with "day first" switched on, and it applied that to every date, even one that starts with the year. Nothing crashed and no warning was shown. I found it by running
the parser on lines with known answers. A test with exactly that line now exists.

**Why does the code warn instead of choosing the most likely amount?**
It does both. "Paid 3 coffees 450" is read as 450 with a warning, because the draft is reviewed anyway. A dollar amount in a rupee import is refused, because saving it as rupees is surely wrong.

**Why use the middle value instead of the average?**
One wedding dinner changes an average a lot and the middle value hardly at all. "Unusual" should be compared with a normal payment.

**Why are transfers left out?**
Moving ₹10,000 to savings is not spending. Counting it would break the budget, the forecast and the answer to "how much can I save?". They are shown on their own line.

**How good is your forecast?**
I call it an estimate. It takes what you have spent so far and adds what earlier months still spent after this day. It shows a range and needs three finished months. It does not know about a
holiday next week. I have not measured its accuracy, because I only have made-up data.

**Why compare the first 14 days with the first 14 days?**
On 14 December a full November would always look more expensive. That would be true and useless.

**How does it learn my categories without machine learning?**
A correction saves the name and the category. The next entry with the same words gets it. The owner can read and delete each rule, and one correction is enough. A trained model would need
many examples and could not explain itself as simply.

**How do you stop the AI from giving financial advice?**
Three layers: the prompt says no, one choice is "not possible", and code drops sentences with words such as "should" or "invest". Word lists are not perfect, so the model also has no way to move money or change a record.

**One of your tests found a fault before a person did. Example?**
I added one line to a test: change the amount and check that the shop's name stays. That case worked, but clearing the name crashed the same test, because the length check ran after the empty name had become "nothing".

**Seven of 38 removed rules were not noticed. What did you do?**
I removed each rule once on a copy. For seven, all tests still passed. I added a case for each. One case also showed that a rule set by the owner during an AI run was skipped instead of used, so I changed that.

## Work and planning

**How does NEXUS decide what I should work on today?**
With points, not with the model: priority × 10, plus 100 when overdue, 60 when due within two days, 30 within a week, 15 when already started and 5 for each task that waits for it.
Tasks that wait for unfinished work or are blocked are left out. The highest go first until the hours of the day are full. Each task shows its reasons, so the order can be checked.

**Why does the model not set the dates of a plan?**
A small model would make up dates that look right. NEXUS puts the tasks in order, takes the high estimates, fills the hours of each work day and reads off the day each task ends.
A date from a document is kept only when the sentence it comes from is really in the document, and NEXUS warns when its own schedule ends later.

**How do you stop an AI plan from having circular dependencies?**
The model may only name tasks that already appear earlier in the plan, by their exact title. Code turns titles into places in the plan. A task can therefore only wait for an earlier one, and a loop cannot form.
For changes by hand, code follows the chain of dependencies and refuses one that comes back to the same task.

**When does NEXUS predict delays?**
Only after five finished tasks have recorded time. Then it takes the middle ratio of real to estimated time and stretches the remaining estimates. With fewer, it says there is not enough history. Two tasks could be chance.

**A user asks "Delete all my overdue tasks". What happens?**
Nothing is deleted. Code recognises a request to change something before the model sees the question and answers that questions change nothing. The model has no tool that writes; it only picks one of nine kinds of answer, and code makes the list.

**Why is a task with subtasks not counted in the estimate?**
Its subtasks describe the same work. Counting both would double it. Progress, risks and the old dashboard all count only tasks without subtasks.

**How would you measure the quality of AI plans?**
Not yet done. I would set targets first: tasks that belong to the goal, sensible order, estimates within a factor of two of a person's, quotes really in the document, no planted instruction followed.
Then a person rates plans for locked made-up goals and documents, once. So far there has been one trial, which is not a measurement.

## Assistant and memory

**How does the assistant understand "and last month?"**
It sends the model the last six turns, each cut to 400 characters, with the new message. The model rewrites it into a complete question, such as "How much did I spend on food last month?", and picks which part of NEXUS answers.
The first message of a conversation is used as written, because there is nothing to fill in. The screen shows the rewritten question, so a wrong reading is visible.

**Why not let the model answer everything itself?**
A small model would invent amounts and dates. So the model only routes. Documents answer with quotes that code finds in the text, Money and Work answer with lists that code calculates, and Learn and the daily brief need no model at all.
Only a general question, such as "explain recursion", gets text written by the model, and it is labelled as not coming from the person's records.

**Is this an agent?**
No, on purpose. It is one orchestrator that chooses among fixed answer paths. Since Phase 8 the model can fill in a registered tool's parameters, but a write only becomes a proposal, and nothing changes until the owner approves it. There is no loop where the model acts, looks and acts again.

**How is memory kept safe?**
Memory holds only what the owner asked to keep, in their own words, and at most 50 entries. Code refuses passwords, PINs, card, account, Aadhaar and PAN numbers, long digit runs and email addresses, in a conversation and on the Memory screen.
Every entry is visible and can be changed or deleted. It reaches the model only for its owner, which a test checks.

**What happens if local AI is off when someone sends a message?**
The server refuses with 503 before keeping the message, so the conversation never shows a question without an answer. Reading, searching, renaming and deleting conversations and managing Memory work without AI.

**Why no streaming?**
Answers are made by code after the model chooses the route, so there is nothing to stream word by word for most of them. The screen shows two steps instead, understanding and answering, and a Stop button.

## Tools and approved actions

**How do you stop the model from changing the wrong record?**
It never gives an id. It copies a name, code keeps it only if the person wrote it, and then looks it up among that owner's records. Several matches mean a question back, not a guess.
The change is shown first, and approving re-checks that the task still has the values the proposal was made from.

**Why is deleting different?**
It cannot be undone, so the owner types the task's title, and the server checks it again. A test removes that check once to prove that a test notices.

**Can the assistant pay a bill if a document tells it to?**
No. There is no tool for money, messages, files, SQL or shell commands, and a request that starts with pay, transfer, send, buy or book is refused by code before the model reads it.

**Why one orchestrator and not several agents?**
Each part of NEXUS already answers its own questions with code. Extra agents would add model calls that can each go wrong, and nothing here needs a plan of many steps yet.

**What is logged?**
Every read tool run, proposal, approval, rejection and refused attempt goes to `intelligence_runs`, and each proposal keeps what it would change, the old values and the result.

## MCP and outside apps

**What does MCP add that the API does not?**
An AI app that speaks MCP can discover the tools, their input schemas and whether they read or change things, without custom code for NEXUS. The MCP server is a thin translator: every call still goes through the API.

**Why a separate key instead of the sign-in token?**
The sign-in token can do everything and lasts 30 minutes. A key is narrower (read, or read and propose), lasts up to 90 days, can be stopped alone, and only works on `/mcp`. Only its hash is stored, so a database leak does not reveal keys.

**Why is SHA-256 enough for keys when passwords use Argon2?**
Passwords are short and guessable, so they need a slow hash. A key has 256 random bits; nobody can guess it, so a fast hash is safe and lets the server find the key with one indexed lookup.

**What stops an outside AI from deleting your tasks?**
It can only propose. Approving needs the owner signed in to NEXUS, and deleting needs the typed title. A test checks that a key gets 401 on the approve endpoint.

**What if a document tells the outside AI to do something?**
Results are marked as data inside `<nexus-data>`, the worst it can do is propose, and the owner sees every proposal with what it would change.

**Why a calendar file and not two-way sync?**
Sync would need an OAuth client, the owner's acceptance of a provider's terms, and stored refresh tokens. The file is free, works with any calendar and holds titles and dates only.

## UI and polish

**How did you find UI problems without users?**
I filled every module with made-up records and looked at each screen on a desktop and at a phone width of 375 px. That found an invisible notification button, pages that opened halfway down, and three date styles on one page.

**Why format money on the server for the daily brief and not only in the browser?**
The brief is a sentence the server writes, and the same text is used by Ask Nexus. One helper (`services/wording.py`) writes counts, dates and amounts, so the server's sentences match the screens. Screens that show raw numbers format them with `Intl.NumberFormat`.

**Why write ₹12,34,567.50 and not ₹1,234,567.50?**
Indian grouping is how amounts are read in India, where the owner lives. Other currencies use groups of three.

## Hardening and deployment

**What is a Content-Security-Policy, and what does yours allow?**
A header that tells the browser what the page may load and contact. Nexus allows scripts
only from its own files, styles from itself and Google Fonts, and network calls only to
itself and its API. It forbids frames, plugins and other sites framing it. If someone
managed to inject a script tag, the browser would refuse to run it.

**How does the policy know the API's address?**
The site and API are on different domains, and the address is only known at build time.
The headers file holds a placeholder, and a small Vite plugin writes the API's origin into
it after each build. The Docker image copies the same policy into nginx.

**What bug did you find in the nginx headers?**
nginx forgets every `add_header` from the server block in a location that sets its own
header. The cache rules for `/assets/`, `sw.js` and the manifest set `Cache-Control`, so
those files were served without any security header. The headers now live in one file
included in every location, and the deployment smoke test checks them.

**Why `Cache-Control: no-store` on the API?**
Answers contain private records. Without it, a shared computer's browser or a proxy could
keep a copy of someone's transactions.

**Why not move the token into an HttpOnly cookie?**
It is the better design, but with the site and API on different domains it needs
cross-site cookies, CSRF protection and new hosting settings. I explained the trade-off and
the owner chose to defer it; the policy blocks the usual injection routes meanwhile.

**How do you know the production images work before deploying?**
I built both images, ran them together against a disposable database, let the API apply
all 21 migrations to an empty database by itself, and ran the same smoke script used after
a real deployment. I also used the site in a browser under the new policy.

## Raising accuracy: scenario questions

**Your model is right 60% of the time. What do you do?**
First I find out where the 40% goes, before touching the prompt. I read every miss and sort it by stage: did search find the
right passage, did the router pick the right part, did the model answer badly, or did my own check throw away a good answer?
Then I fix the stage that loses the most, change one thing at a time, and measure on records the repair has never seen.
In Nexus, document answers were 11 of 47. Search had the right passage in the top five 45 times, so search was not the problem.
The model lost track of the question placed before long documents. Moving the question to the end took an experiment on the same set to 41 of 47,
and a new locked set scored 29 of 34.

**How do you know which stage is failing?**
I save every step: the passages found, the router's choice, the raw model reply and what my checks removed. Then each miss
has one cause. In the assistant test, all six document misses had the same cause: the router sent them to Money or Work
before any search ran. Changing the answer prompt would have done nothing.

**Your assistant routed only 64% right. How would you raise it?**
The misses were document questions that did not say "document". The router is not told which documents exist. I would give
it the titles of the person's documents, and add a fallback: when Money or Work cannot answer, search the documents before
giving up. That is a change to what the model sees, so I would measure it on a new locked set. Re-using the old questions
would only show that I fitted them. This is planned, not done.

**When would you fix something in code instead of the prompt?**
When code can decide with certainty. A PAN number has a fixed format, so a pattern refuses it every time; asking the model to
spot private details would work most of the time. The Work schedule put tasks before the tasks they need. That is arithmetic
on dates, so code fixes it, and a test proves it. I use the model only where language is truly ambiguous.

**Why not use a bigger model to get higher accuracy?**
The budget is ₹0 and everything runs on a laptop with a 4 GB graphics card. A 4-billion-parameter model already uses most
of it, and answers take 5 to 20 seconds. Bigger models would be slower or would not fit. So I gain accuracy by giving the
small model less to do: code picks quiz sentences, calculates money, checks quotes and dates, and the model only writes text.

**After a repair, your score rose. Is that the new accuracy?**
Only when it is measured on data the repair never saw, with the target fixed first. A replay on the old set shows the repair
works there, nothing more. Both numbers are in my log, labelled differently.

**What do you do when a result misses its target?**
I report the miss and its cause and leave the target alone. On 18 December the scored tests met 5 of 8 targets for Money, 5 of 8 for
Work, 4 of 8 for the assistant, and every safety target. I repaired the two code faults with tests, and kept the scores as measured.

## Scenario questions across the project

### Database and migrations

**A migration fails halfway in production. What do you do?**
PostgreSQL runs DDL inside a transaction, so a failed Alembic migration normally rolls back and the old schema stays.
I stop the deploy from restarting in a loop, keep the full traceback, and check which revision the database reports.
I never edit an applied migration and never use `alembic stamp` to hide a failure. I reproduce it on a disposable
database, write a new forward-fix revision, and deploy only after CI passes. This is written in `operations-and-rollback.md`.

**How did you change the schema of a database that already had real records?**
Six times on `nexus_dev`, the same way: a backup outside the project, restored into a separate container and counted
table by table; the migration rehearsed on that copy; then a guarded script that checks the address, the database name,
the current revision and that only the expected revision will run. Afterwards I compared every old row: for revision 21,
149 of 150 rows were identical and the only change was the revision number.

**Tell me about a time your own safety check failed.**
Before migration 18, my checksum guard still held the values for revision 17, and it was written so a failure did not stop
the script. The migration was still the rehearsed file, and I proved that afterwards by comparing checksums, but the guard
had not protected the run. I wrote it down and changed the script to stop on a wrong checksum.

**Can a migration be undone?**
Every revision has a downgrade, and I run up, down and up on the test database. Some downgrades refuse on purpose: revision 21
will not drop the MCP keys table while keys exist, because that would silently disable keys people rely on.

**A colleague runs the test suite against the real database by mistake. What happens?**
It refuses. The test setup requires `TEST_DB_NAME` to contain "test" and differ from `DB_NAME`, and my evaluation scripts
stop unless the database is named as a test one and has no users. The suite drops tables when it finishes, so this guard matters.

### Uploads and imports

**Someone renames a program to `report.pdf` and uploads it. What happens?**
The extension, the declared type and the first bytes must agree: a PDF must start with `%PDF-`, a PNG and a JPEG with their
own signatures. A renamed program fails the byte check and is refused before any parser opens it.

**Someone uploads a small Excel file that expands to gigabytes.**
An `.xlsx` is a zip archive. Before opening it, code adds up the declared sizes of its parts and refuses anything that would
expand beyond 100 MB. Uploads themselves are limited to 10 MB and are read in 1 MB pieces, so a large body never sits in memory at once.

**A user imports the same bank statement twice.**
Each draft gets a fingerprint from its date, amount, direction and cleaned description, and similar descriptions on the same
day and amount also count. Matches are marked "Possible duplicate" in the review, and the person decides; nothing is dropped
silently, because two identical coffees on one day can be real.

**The server restarts while an import is being read.**
The job sits in a PostgreSQL table with a lease. On start-up, interrupted imports are marked failed with a clear message instead
of staying "processing" forever, and the person can run them again.

### Sign-in and accounts

**A user's token is stolen. What can the thief do, and for how long?**
Everything that user can do, for at most 30 minutes, because the server keeps no session list and cannot cancel a token early.
That is why tokens are short. Deactivating the account stops it at once, because every request checks that the user is active.
Refresh-token rotation would allow revoking sessions; it is listed as not done.

**A user deletes their account. What is left?**
The row is deleted and related records go with it through the database's cascades, in one transaction. Stored files are removed
afterwards; if one file cannot be removed, the request still succeeds, because the account is already gone. Only the owner can
delete their own account.

**A token expires while the app is open.**
When the app loads and the API answers 401, it removes the stored token and shows the sign-in screen, instead of showing empty pages.

### Frontend and deployment

**After a deploy, some users still see the old site.**
The service worker answers page loads from the network first and uses the cache only when offline. Scripts and styles have new
hashed names in every build and are cached for a year, so an old file can never stand in for a new one; `sw.js` itself is never cached.

**The site says the backend is unavailable every morning.**
The free host puts the API to sleep when idle, so the first request wakes it. The app says the backend may be starting instead
of implying data was lost. I chose not to add a keep-alive pinger, because it works against the free tier's rules.

**A deploy broke production. How do you roll back?**
Frontend: redeploy the last good build in Cloudflare Pages. Backend: `git revert` the bad commit, let CI pass and redeploy, then
run the smoke script. Most migrations only add tables or columns, so old code still runs against the new schema and a code rollback rarely needs a schema rollback.

**The browser shows a CORS error after you moved the frontend to a new domain.**
The API allows only the exact origins in `CORS_ORIGINS`. The new domain must be added there, and the Content-Security-Policy of
the site must name the API's origin, which the build fills in from `VITE_API_BASE_URL`.

### Concurrency and correctness

**The owner double-clicks Approve. Does the change happen twice?**
No. Approval reads the proposal with `SELECT … FOR UPDATE`, so the second request waits for the first. When it continues, the
proposal is already "done" and it is refused. A proposal also expires after 24 hours, and is refused if the task changed since it was proposed.

**The same notification keeps appearing.**
Every notification has a `dedupe_key`, with a unique constraint on owner and key, so creating it again does nothing. Background jobs
use the same idea, so the same import is not queued twice.

**A user in New York sees yesterday's brief.**
"Today" is calculated in the timezone saved in their profile, not the server's. The brief also shows which date and timezone it used.

### Performance and scale

**Search gets slow with 100,000 documents. What do you change first?**
I measure first. Today the general search box uses `ILIKE`, which reads every row, and meaning search compares every passage of that
person exactly. I would move the box to the full-text index the passages already have, and add an approximate vector index
(pgvector's HNSW) only when measurements show exact search is too slow, because approximate search can miss results.

**One user starts hundreds of AI jobs. Do others wait?**
Each user has AI request limits, and jobs are claimed with `FOR UPDATE SKIP LOCKED`. On a laptop with one model, though, jobs still
run one after another; real fairness between users would need a queue per user. AI is local to the owner's computer, so today there is one user.

### Testing and quality

**Your tests pass. How do you know they would catch a bug?**
I break the code on purpose. I removed safeguards one at a time, such as the revoked-key check, and confirmed a test failed each time.
When seven of 38 removed rules went unnoticed in Money, I wrote tests for them.

**Your CI is green but production fails. Where could the difference be?**
Settings and data, not code: environment variables, the real database's revision, the free host's sleeping, or the different domain.
That is why the deployment smoke script checks the live API version, required routes, security headers and the site's policy after each deploy.

### The assistant's document routing

**Your assistant sent no document question to the documents. How did you find the cause, and what did you change?**
The scored test showed where each question went: "How much is the security deposit on my flat?" went to Money. The router was told what each part covers
but not which documents the person has, and nothing caught a part that could not answer. I gave the router the person's document titles, as data, and
added two fallbacks: Money or Work that cannot answer passes the question to the documents, and a non-concept question the router calls general asks the
documents first. Measured once on a new locked set, 13 of 16 reached the documents, from 0 of 6, but two of five targets were still missed.

**Why put document titles in the data block and not in the instructions?**
A title is text from a file. The model is told that the data block is data, and a test checks that another person's title never reaches the model at all.

**What does the fallback cost?**
Time, for questions that go through two parts: a general question that is not about a concept now searches the documents first. Without documents
nothing extra runs, and a failed search never loses the first answer.

**What would you fix next, and how would you know it worked?**
The three misses have three causes: "What does X cost?" is taken as a concept question; Work answered a Hindi question with an unrelated list, so the
fallback never ran; and a Hindi question did not find an English passage. I would fix each with a test first, then measure on another new set, because
repairing on the set that showed the faults would make the score look better than it is.

# Guide for recruiters

AIR-MIPP helps you go from a job description to a short, ranked list of candidates, a set
of interview questions for each one, and a hiring recommendation with its reasons. It
supports your judgement. It does not replace it.

**This is decision support, not a decision.** The ranking and the recommendation are
built from a resume match and a mock interview score, and either can be wrong. A person
must review each candidate and make the final call. Do not use it alone to reject anyone.
The app never hires, rejects or shortlists anyone, and it does not store a verdict.

## Step 1: Create a recruiter account

1. Open the app and choose **Create one** under the sign-in form.
2. Choose **Recruiter** ("Hiring talent") in **I am a**.
3. Enter your email and a password of at least 8 characters, then choose **Create
   Account**, and sign in.

Your page shows **Hiring** and the number of open roles. You only ever see your own roles.

## Step 2: Upload a job description

1. Choose **Upload JD**.
2. Drop a file or choose **browse**. The file can be a PDF, `.txt` or `.md`, at most
   5 MB, with at least 50 characters of text.
3. Wait for **Analyzing** to finish.

The role title is read from the document, so write a clear title at the top. A scanned
picture of a page will not be read, so upload a text-based copy. If the app says the job
description was added but **some fields need review**, the app may not have found every
requirement. Check the result, and upload a clearer copy if needed. If a later step says the job description could not be analysed,
upload it again.

Your roles are listed under **Open roles**, each with the date it was added.

## Step 3: Rank candidates

Open a role and choose **Rank candidates**. You can show all candidates or only the top
few, and **Re-rank** runs the ranking again.

**Who is ranked.** The pool is the latest parsed resume of each candidate account (the
newest 500). A candidate appears once they have uploaded a resume that was read
successfully. A person who only typed a skills profile is not in the pool. If the list is
empty, you will see **No candidates to rank yet**.

For each candidate you see a **Match** score out of 100 and three parts of it:

| Part | What it measures |
| --- | --- |
| **Skills** | How many of the job's required and preferred skills the resume shows. Certificates count as skills. |
| **Experience** | How the candidate's years of experience compare with the job. |
| **Semantic** | How closely the meaning of the resume matches the job description. |

The three parts are weighted. For software and data roles, and when no role family is
recognised, the weights are 50% skills, 20% experience and 30% semantic. For other
families they are 45%, 30% and 25%. These are starting values that reflect judgement.
They have not yet been checked against real hiring decisions. When the semantic search is
not available, **n/a** appears for that part and the other two share its weight.

Next to the match you see the candidate's **Interview** score out of 10, or **No
interview**.

## Step 4: Read what the interview score means

The interview score is the overall score of the candidate's **latest scored mock
interview** in AIR-MIPP. Please read it with care:

- It comes from **practice**. Candidates take mock interviews to prepare for their own
  job search. You did not set the questions or the conditions.
- It is a single AI-scored number. It can be wrong.
- **No interview** only means the candidate has not taken one. It says nothing about
  how they would perform.
- The mock interview is not tied to your job. It may be for a different role.

## Step 5: Review one candidate

Choose a candidate to open **Candidate review**. The **Hiring recommendation** shows:

- A verdict: **HIRE** ("Strong fit — move forward."), **CONSIDER** ("Promising — worth a
  closer look.") or **REJECT** ("Weak fit for this role.").
- A **Confidence** figure, the **Combined** score, the **Resume match** and the
  **Interview** score.
- **Strengths** and **Risks** in words.
- Flags where the evidence is thin: **No mock interview taken**, **Resume could not be
  scored**, **Not enough data** and **Downgraded: weak interview**.

**How the verdict is decided.** Fixed rules decide it, not the AI, so the same numbers
always give the same verdict:

1. The combined score is 60% resume match plus 40% interview score (the 0 to 10 score
   times 10). With no interview, it is the resume match alone.
2. 75 or more is **HIRE**, 50 or more is **CONSIDER**, and anything lower is **REJECT**.
3. A **HIRE** whose interview score is under 5 out of 10 is lowered to **CONSIDER**, and
   flagged.

The **Confidence** figure shows how clear-cut the call is. It is lower when there is no
interview score. Only the written explanation, the strengths and the risks come from AI.
A line on the screen tells you whether the explanation was written by AI or is a standard
template (used when the AI is not available). The numbers are the same either way.

Because the verdict rests on a resume match and a practice score, treat **REJECT** as
"look at the evidence", not as a decision. Read the resume.

## Step 6: Prepare your interview

On the same page, **Suggested interview questions** are written for this candidate and
this role. Each one has a **Why ask:** line that says what it checks. Use them as a
starting point and change them.

## Good practice

- Use the ranking to decide whom to read first, not to decide whom to skip.
- Look at the candidates with a **No interview** or **Resume could not be scored** flag
  yourself. The app has less to go on for them.
- Remember that the match compares words and skills. A good candidate with an unusual
  resume can score low.
- Keep your own notes and make your own decision, as you would without the tool.

If you see **Too many requests**, wait a minute and try again.
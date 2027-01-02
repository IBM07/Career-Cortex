# Career Cortex

Hand it your resume. It collects job postings from company job pages and remote job sites, scores each one against your skills, and shows which skills you're missing. It runs on your own computer, and your resume never leaves it.

**[See what it does and try the demo](https://career-cortex.vercel.app)**

![A list of jobs with match scores, showing the skills you have and the ones you're missing. Sample data.](docs/matches.png)

## Run it

You need Python 3.10 or newer.

```bash
git clone https://github.com/IBM07/Career-Cortex.git
cd Career-Cortex
pip install -r requirements.txt
python api.py
```

Open http://127.0.0.1:5000, add your resume as a PDF, and choose **Find jobs**. Jobs are stored in `data/career_cortex.db`, which is created for you.

### Add Ollama for better reading

Without a model, Career Cortex finds skills by matching known names in the text. That works, but it misses unusual skills and can't suggest job titles from your resume. A local model does better:

1. Install [Ollama](https://ollama.com) and start it.
2. Run `ollama pull qwen3.5:4b-q4_K_M` (3.3 GB).

The app notices it by itself. On a laptop with an 8 GB graphics card, this model read a job in about 1 second. `qwen3.5:9b-q4_K_M` (6.6 GB) took about 2 seconds and missed fewer skills. To use it, pull it, copy `.env.example` to `.env` and change `OLLAMA_MODEL`. To see how well and how fast a model reads on your computer, run `python check_ollama.py`.

## How it works

| Step | File | What happens |
|---|---|---|
| Collect | `company_feeds.py`, `feeds.py`, `job_search.py` | Reads company job pages and two remote job sites, and stores each posting that fits |
| Read | `extractor.py`, `resume_parser.py` | Ollama, or keyword matching, finds the skills in postings and in your resume |
| Compare | `skills.py` | Score = skills you have ÷ skills the job asks for. "React.js" and "React" count as the same skill |
| Update | `resume_layout.py`, `resume_update.py`, `resume_pdf.py` | Rebuilds your resume, adds the skills you confirm and prints it as a PDF. Suggested lines with a word, number or skill you didn't give are rejected |
| Fit | `experience.py`, `places.py`, `nationality.py` | Hides jobs that ask for too much experience or aren't open to your country |
| Apply | `answers.py`, `resume_facts.py`, `form_rows.py`, `extension/` | Fills in application forms in Chrome for you to check |
| Show | `api.py`, `web/` | A local web app |

Himalayas and Jobicy are sent the job title, and the country and experience level if you set them. Companies are only asked for their job lists and postings, so they don't see what you search for. The ones on SmartRecruiters are also sent the country.

Your resume's text is kept in the database on your computer until you choose **Delete my resume and details**, which also deletes your details and kept answers. The PDF you add isn't kept. Scanned resumes can't be read, and the new PDF can only show Latin and Cyrillic letters.

### Which jobs you see

- **Experience comes first.** Your years of work are read from the dates in your resume, and you can change them. A job's level comes from its title and the years it asks for, because job sites often label "5+ years" jobs as junior. Jobs more than one level away, or asking for over 2 years more than you have, are hidden. Jobs at your level rank above ones a step away unless those match your skills far better.
- **Country.** Choose where you can work from, and you only see jobs open to people there, including office jobs. Without a country, company job pages only add remote jobs.
- **Nationals-only jobs are marked.** Roles such as "UAE nationals only" say so next to the company name. It's read from the posting, so an unusual wording can be missed.
- **Your own list.** Save a job, or mark it as applied, and it appears under **Saved**. Those jobs stay after they close, marked as closed.
- **Missing a skill you have?** Open the job, choose **I have some of these** and tick them. Say where you used one, and Ollama suggests a line for your resume. Each change waits for your approval. You get a copy of your resume for that job as a PDF, in the app's own clean layout.
- **Closed jobs go.** Each search removes stored jobs, except your own list, that a company no longer lists, and jobs whose closing date on Himalayas or Jobicy has passed.
- **Related titles count.** "AI Engineer" also finds "Machine Learning Engineer" and "Forward Deployed Engineer" on company pages. At most 5 such jobs come from one company.
- **Related skills count.** If you know PostgreSQL, a job asking for SQL isn't a gap. The list is in `skill_implies.json`.

## Fill in applications in Chrome

An optional extension fills in application forms. **It never submits.** You check each form and press Submit yourself.

1. Open `chrome://extensions`, turn on **Developer mode**, choose **Load unpacked** and pick the `extension` folder. It also works in Edge.
2. In Career Cortex, open **Resume** and fill in **Your details**.
3. Under **Saved**, tick up to 10 jobs, or use **Select all**, and choose **Fill in applications**. Each opens in its own tab.

A panel on each form lists what was filled in, what AI wrote or chose, and what's left for you. The first time you press Submit, a message shows what to check. Press Submit again to send the form. Your resume is attached: the copy for that job if you made one. When a form's confirmation page appears, the job is marked as applied.

- **It doesn't guess.** Work permission comes from the countries you list. Questions about gender, health, past employers or agreements are left for you, and so is anything not in your details. Other fields can still be wrong, so read the form before you send it.
- **Work history and education come from your resume.** Job titles, companies, dates, degrees, skills and certificates are copied from it, and a row is added for each job. If your resume is unclear about one, it's left for you.
- **Yes needs proof.** "Have you built ...?" is answered Yes only if a line in your resume says so, and the panel shows that line. It never answers No just because your resume doesn't mention something.
- **Written answers are drafts.** Ollama writes them from your resume, straight into the form. Each one has **Copy** and **Clear** in the panel. If a company says it doesn't accept AI answers, nothing is drafted. Unusual wording can be missed.
- **Keep an answer.** When you change something, the panel asks whether to keep it, and **Undo** takes it back. You can also choose **Remember my answers**, and the next form that asks the same question is filled in. If a field isn't listed, choose **Add a field** and click it on the page.
- **Move the panel.** Drag it by its top bar if it covers a button.
- **Where it works.** Greenhouse, Lever, Ashby and SmartRecruiters forms by itself. On any other site, press the extension's icon on the form. Chrome asks once whether to allow that site, and after that it works there by itself. You can remove sites under **Apply faster**. It may not manage every form.
- **Where your details go.** They stay on your computer until they're put in a form. Some job sites upload your resume as soon as it's attached, before you submit.
- **Reports.** To find out why a form wasn't filled in well, a report of each one is kept in `data/forms`. It has the questions and how the page is built, not your answers. Look through it before you share it. The app's log is in `data/app.log`. Both are deleted with **Delete my resume and details**.

What's planned and what still needs testing on real sites is in [ROADMAP.md](ROADMAP.md).

## Where jobs come from

- **Company job pages.** `companies.json` lists over 100 companies whose job pages have a public feed (Greenhouse, Lever, Ashby or SmartRecruiters), and "Apply" opens the company's own page. Lists are kept for 6 hours, so the first search takes longer than the next. The companies on SmartRecruiters are only searched when you choose a country.
- [Himalayas](https://himalayas.app) and [Jobicy](https://jobicy.com), through their public feeds. Every job links back to its original posting.
- Y Combinator and Wellfound are optional. They need Chrome and `pip install -r requirements-browser.txt`:

```bash
python yc_scraper.py "python" --limit 30
python wellfound_scraper.py --limit 30   # opens a browser for you to log in
```

Y Combinator shows visitors only about 30 jobs, so expect a few matches per search.

You can also search from a terminal: `python job_search.py "backend engineer" --country Germany --years 3`.

### Add a company

Open the company's job page and look at the address. If it contains `greenhouse.io/NAME`, `lever.co/NAME`, `ashbyhq.com/NAME` or `smartrecruiters.com/NAME`, add that name to `companies.json`, then run `python company_feeds.py` to check that it works. Pull requests with more companies are welcome.

## Settings

All optional, in `.env`:

| Name | Default | Meaning |
|---|---|---|
| `OLLAMA_MODEL` | `qwen3.5:4b-q4_K_M` | Model that reads resumes and postings |
| `JOBS_PER_SOURCE` | `60` | Most jobs one search collects from each source |
| `PORT` | `5000` | Port the app runs on |
| `CAREER_CORTEX_DB` | `data/career_cortex.db` | Where jobs and your resume are stored |

## Work on it

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The web app and the public page are in `web/` and need Node 22 or newer. The built app is committed in `static/app/`, so rebuild it after changing `web/`.

```bash
cd web
npm install
npm run dev        # app, with python api.py running
npm run dev:site   # public page
npm run build      # type check and build both
```

The public page is a static site. `vercel.json` holds its build settings.

To add a job source, write a generator in `feeds.py` that yields jobs, and add it to `FEEDS`.

## License

[MIT](LICENSE)

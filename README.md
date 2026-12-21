# fwaat: fifty words at a time

A skill for Claude that turns a research paper, essay or report into picture cards you can read on a phone. No card holds more than fifty words. You do not need to code.

**See one:** [What is an AI really aiming for?](https://lfe.econforeverybody.com/fwaat/learned-optimization/), made from a 39-page paper. We built that page first, by hand, and the skill grew out of it. Yours will have the same look and a simpler menu.

Each paper starts with a quick glance, usually five to seven cards. Longer sections can sit behind it for readers who want more. When you have made more than one, the skill looks for ideas that meet and writes a bridge card that says how they join. Claude is told to wait for your approval before any link goes public.

## Use it in Claude Code

1. Copy `skill/fwaat` into `~/.claude/skills/`.
2. Say: *fwaat this paper*, and give a link or a PDF.
3. Claude shows you the words, and any links it proposes, before it draws anything. Correct them.
4. Claude draws the pictures, builds the page and checks it in a browser.

Your cards go in a folder called `fwaat` in your home folder. To keep them somewhere else, write that path in `~/.config/fwaat-library`. To add rules of your own, put a file called `HOUSE.md` in the library.

**What it needs:** Python 3.12 or later. Ask Claude to set up the rest: Pillow, numpy, [Playwright](https://playwright.dev/python/) with Chromium for the browser check, and Poppler for reading PDFs. OpenAI's [Codex](https://github.com/openai/codex) command-line tool draws the pictures. It needs its own account, sends your picture descriptions to OpenAI and uses up some of your allowance. Without Codex, put your own pictures in the paper's `pictures` folder.

I have not tried it in claude.ai, in ChatGPT, or on Windows. [Tell me what happens](https://github.com/ashishefe/fwaat/issues) if you do.

## Share the cards

The `web` command writes a folder of plain files that any web host can serve. The link opens in one tap from WhatsApp and shows a title and a picture. The folder holds only papers and links marked approved. Each run replaces that folder, so copy it to your site instead of adding files to it.

## What it gets wrong

- An AI writes the words. In our trials it repeated claims from a paper's text that the paper's own tables did not support. The skill now tells it to check both. Read the cards against the source before you share them.
- A summary this short leaves most of a paper out.
- The checks run in Chromium. Nobody has tested the cards on Safari, on a real iPhone or with a screen reader.
- The typeface comes from Google Fonts, so a reader's phone contacts Google.

## Do better

- Test the cards with real readers, and say where they stumble.
- Make it work with other picture tools.
- Test it on Safari and with a screen reader.
- Find a good way to show a chart or a table on a card.

## Credits

The first explainer is made from "[Risks from Learned Optimization](https://arxiv.org/abs/1906.01820)", by Evan Hubinger, Chris van Merwijk, Vladimir Mikulik, Joar Skalse and Scott Garrabrant. Ashish Kulkarni made this with Claude and Codex. He does not write code, so expect rough edges.

## For developers

Run the tests with `python3 -m pytest tests` (install pytest first). To make a zip of the skill, run `sh tools/make_zip.sh`.

Licensed under the [MIT License](LICENSE).

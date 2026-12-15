# Contributing to Zaal

Thank you for your interest in contributing! / از علاقهٔ شما به مشارکت متشکریم!

## Getting started

```bash
git clone https://github.com/<you>/zaal.git
cd zaal
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py test        # make sure everything passes
python manage.py runserver
```

## What to work on

- Check the **Roadmap** section in [README.md](README.md) and open issues.
- New STT engines are especially welcome — subclass `BaseEngine` in
  `transcriber/engines/`, implement `_load()` and `_transcribe()`, and register
  the class in `registry.py`. Keep heavy dependencies optional
  (guard imports inside methods, implement `is_available()` and `install_hint()`).
- Improvements to Persian text normalization (`transcriber/engines/base.py`)
  need test cases in `transcriber/tests.py`.

## Guidelines

- Run `python manage.py test` before submitting a PR; add tests for new behavior.
- Keep the UI fully local: no CDN links, no external fonts or scripts.
- Persian UI strings stay in Persian; code comments may be Persian or English.
- Keep engines framework-independent — no Django imports inside
  `transcriber/engines/`.
- One feature per pull request, with a clear description.

## Reporting bugs

Open an issue with: your OS and Python version, the engine and model used,
the full error message, and — if possible — a short audio sample that
reproduces the problem.

## License

By contributing, you agree that your contributions will be licensed under the
[MIT License](LICENSE).

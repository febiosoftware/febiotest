# Running the tests

From the repository root, make the source package available and run all tests:

```powershell
$env:PYTHONPATH = "src"
python -m unittest discover -s tests
```

For more detail, use `python -m unittest discover -s tests -v`. The tests check
command-line argument combinations and do not require FEBio to be installed.


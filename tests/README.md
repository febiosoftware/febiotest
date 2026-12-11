# Running the tests

After installing the package as described in the main README, run all tests from
the repository root:

```powershell
python -m unittest discover -s tests
```

For more detail, use `python -m unittest discover -s tests -v`. The tests check
command-line argument combinations and do not require FEBio to be installed.


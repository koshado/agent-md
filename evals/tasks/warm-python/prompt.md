app/runner.py keeps a Python with PyTorch already loaded (the Warm class), so that a submit doesn't have to wait for the import. Three things go wrong with it:

- If the waiting Python dies just as a submit takes it, the submit crashes. It should run the normal way instead.
- A waiting Python that reaches its idle limit ends, but leaves its temporary folder behind.
- If the server is killed while a submission is running, whatever the submission itself started keeps running. All of it has to stop once the time limit has passed, like the submission does.

Please fix these.

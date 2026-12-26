shared/skills/no-ai-slop/scripts/prose_check.py misreads some of my documents:

- In my thesis the appendix comes after the references, and nothing after the references is read. It happens with \bibliography, with \printbibliography and with a thebibliography list. The references themselves should stay out.
- In Markdown, inline code with a dollar sign in it, like `$HOME`, garbles the text up to the next dollar sign.
- The line numbers are too low after a Markdown link or citation that wraps over two lines.
- "These results show" should count as referring back to the sentence before (the measure "this, these or such with a noun"). "This results in" should not.

Please fix these. Leave papers.json alone, I'll learn it again myself afterwards.

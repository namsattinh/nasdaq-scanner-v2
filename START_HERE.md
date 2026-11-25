# NASDAQ Scanner — clean start
1. Keep old production untouched until inventory, backup/restore or explicit data-loss acceptance. Do not delete shared cloud resources.
2. Create a new empty private GitHub repository `nasdaq-scanner-v2` (README only is fine). Do not fork or import old code. Restrict Claude GitHub App to the new repo.
3. Upload these Markdown files through GitHub Add file > Upload files, or create them in the browser. Open Claude Code Web with the new repository and paste PROMPT.md.
4. Claude builds and tests autonomously. Use browser-based OCI Cloud Shell for any essential bootstrap. No local terminal, keys or persistent project files required.
5. Provision only verified free resources with owner approval; if no spare free capacity, stop and request a safe cutover decision. No PAYG.
6. After new system acceptance, separately approve old resource cleanup using CLEANUP.md.

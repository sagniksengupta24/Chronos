# Local trust model

Use synthetic data and trusted Rust model implementations. Models are compiled with host permissions. There is no plugin sandbox. Do not run unreviewed Rust projects. Input and trace files are treated as data. The browser lab contains a compiled WebAssembly engine with numeric controls only. It works offline. Opening an HTML report from an unknown party still executes that party's scripts.

Use fresh, trusted output directories. The reader checks final path type and bounded file lengths. It does not isolate malicious parent directories or concurrent filesystem changes. BLAKE3 digests detect corruption relative to a trusted reference. Bundles are unsigned. Never use inspect alone to accept a claimed model result. Replay against the reviewed local build.

Do not include sensitive input, tokens or real customer data. Limit sweep sizes on shared machines. The runner uses bounded traces in memory and a trusted single writer. Public hosting and untrusted multi-user execution have not been reviewed.

Only resume checkpoint images you created or obtained from a trusted source. Obtain the digest independently. Local pinned experiments are stored without encryption. Use synthetic data. The service tests start disposable local workers, set up temporary databases, then stop those workers. The process recovery test terminates its own child after a committed write. Never point a test at a production deployment. Run the editor extension only in a trusted workspace with an audited binary. Review the optional dependencies before installing them.

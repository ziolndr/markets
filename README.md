        # MARKETS

        **Find market structure and signals by meaning.**

        Domain: `markets.actualgeneralintelligence.com`  
        Renderer: `market-v1`  
        Shared measurement space: ARBITER 72D

        This is an independent vertical product. It owns its interface,
        lane contract, release manifest, and quality standard. SUMMON can
        federate its approved releases without flattening its renderer.

        ## Admitted result types

        - `stock`
- `etf`
- `fund`
- `etn`
- `preferred_stock`
- `warrant`
- `stock_quote`
- `etf_quote`
- `fund_quote`
- `index_quote`
- `crypto_quote`
- `commodity_quote`
- `trade_signal`
- `market_signal`

        ## Current bridge sources

        - `signals`
- `markets`
- `commerce`

        The bridge API filters the universal SUMMON ranking without
        reranking it. The next migration step is to point this project at
        its own vertical release service.

        ## Local development

        ```bash
        ./RUN_LOCAL.command
        ```

        Open:

        ```text
        http://127.0.0.1:8817
        ```

        ## Deployment

        The project is Vercel-ready:

        - `api/search.js`
        - `api/manifest.js`
        - `vercel.json`

        Set `SUMMON_BACKEND_URL` to the universal SUMMON backend until the
        vertical field server is promoted.

        ## Release contract

        `field/releases/current` points to an immutable release manifest.
        The manifest references existing durable shards without moving or
        mutating the universal field.

# Monitoring confirmation-depth evidence (S2.10 partial)

For EVM, UTXO, and TRON monitoring transfers, AMLPro can report an observed confirmation depth when the provider returns a confirmed transfer with a numeric inclusion height and a current numeric head. The calculated value is head minus inclusion height plus one.

This is an observation, not a finality guarantee, configurable confirmation threshold, or risk classification. If a provider reports pending status, missing height, an unverified network height model, or an inclusion height above the observed head, the API reports that state without inventing a depth. The mismatch can reflect provider lag or a reorganization and is not itself proof of either.

EVM and TRON indexer reorganization tests already exist in test_evm_indexer.py and test_tron_indexer.py. S2.10 remains in progress until monitoring exposes this evidence, all relevant network-specific models are verified, and broader reorg/finality fixtures are accepted.

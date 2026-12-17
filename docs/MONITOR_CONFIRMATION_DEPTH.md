# Monitoring confirmation-depth evidence (S2.10 partial)

For EVM, UTXO, and TRON monitoring transfers, AMLPro can report an observed confirmation depth when the provider returns a confirmed transfer with a numeric inclusion height and a current numeric head. The calculated value is head minus inclusion height plus one.

This is an observation, not a finality guarantee, configurable confirmation threshold, or risk classification. Block heights are accepted only as nonnegative integer values, canonical decimal strings, or canonical lowercase `0x`-prefixed hexadecimal quantities. Booleans, floats, signed or noncanonical strings, and malformed values remain unknown rather than being coerced. Decimal strings are limited to 78 digits and hexadecimal quantities to 64 nibbles before conversion, bounding provider-controlled parsing work. Parsed heights are also limited to the unsigned 256-bit range; oversized integers or strings remain unknown.

If a provider reports pending status, missing height, an unverified network height model, or an inclusion height above the observed head, the API reports that state without inventing a depth. The mismatch can reflect provider lag or a reorganization and is not itself proof of either.

EVM and TRON indexer reorganization tests exercise rollback of block records. The S2.10 follow-up also inserts synthetic transfers before a block-hash replacement and asserts that orphaned activity disappears while canonical replacement activity remains. These fixtures validate index-store rollback behavior only; they do not establish network finality. S2.10 remains in progress until monitoring exposes this evidence, relevant network-specific models are verified, and broader reorg/finality fixtures are accepted.

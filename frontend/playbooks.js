// AMLPro: investigation playbooks page.
'use strict';
(function () {
  const e = s => escapeHtml(s);
  let current = null;
  let listVersion = 0, selectionVersion = 0;

  function clearSelection() {
    current = null;
    selectionVersion++;
    $('pbCaseRow').classList.add('hidden');
    $('pbAdd').disabled = true;
    $('pbMessage').classList.add('hidden');
    $('pbDetail').innerHTML = '';
  }
  const list = items => '<ul style="margin:6px 0 10px 18px;padding:0">' + items.map(i => `<li>${e(i)}</li>`).join('') + '</ul>';

  const TYPOLOGY_LIBRARY = [
{
  "id": "rapid-movement",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:rapid_movement",
    "monitor:rapid_pass_through"
  ],
  "title": "Rapid movement (pass-through)",
  "scope": "Timing pattern. It does not show who controls the wallet.",
  "looksLike": "Money comes in and most of it leaves again soon after.",
  "rule": "Indicator: an incoming transfer, then one outgoing transfer of the same asset of at least 90% of that amount within 60 minutes. It needs at least 2 such in/out pairs. Watch alert: 90% to 110% of one incoming transfer leaves in the same asset within 60 minutes, in one or more transfers. A window with more than 20 later transfers is skipped.",
  "example": "Invented example (synthetic / illustrative only): a wallet receives 2.0 ETH at 10:00 and sends 1.9 ETH at 10:12. The next day it receives 5 ETH and sends 4.8 ETH 20 minutes later. That is 2 pairs.",
  "counterexample": "Only 1 pair exists, or the outgoing transfer is 89% of the incoming one. The indicator does not trigger.",
  "ordinary": [
    "An exchange or payment service moving deposits to another wallet.",
    "A trader who moves funds as soon as they arrive.",
    "A DeFi swap or deposit made in several steps."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "The indicator does not prove that the outgoing money is the same money that came in. One outgoing transfer can match more than one incoming transfer.",
    "The alert needs a watch that covers both directions and the asset."
  ],
  "nextChecks": [
    "Open both transactions and compare amounts and times.",
    "Check who the recipient is and whether it has a sourced label.",
    "Trace forward from the outgoing transfer."
  ],
  "appears": "Wallet intelligence → Behavioural indicators. Watchlist and alerts: alert “rapid_pass_through”.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "recipient-splitting",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:splitting"
  ],
  "title": "Recipient splitting (structuring-like pattern)",
  "scope": "Transfer-pattern heuristic only; it is not a legal or regulatory structuring classification.",
  "looksLike": "Money is sent out to many different addresses in one step or in a short burst.",
  "rule": "One transaction with at least five distinct recipients (5 or more), or at least five distinct recipients within 60 minutes after an incoming transfer.",
  "example": "Invented example (synthetic / illustrative only): a wallet receives 1,000 USDT at 09:00. By 09:40 it has sent 200 USDT each to 5 different addresses.",
  "counterexample": "Five outgoing payments reach only four distinct addresses in the entire sample. Repeated payments to one address do not increase the recipient count.",
  "ordinary": [
    "Payroll, supplier payments or an airdrop.",
    "An exchange or custodian paying many customer withdrawals.",
    "Treasury or DeFi activity."
  ],
  "limitations": [
    "A recipient count alone does not establish concealment, intent or a legal threshold.",
    "Only the retrieved history is checked. More history can change the result.",
    "Amounts are not compared. Small and large payments count the same, and the burst rule counts all assets together."
  ],
  "nextChecks": [
    "List the recipients and check their labels.",
    "Check whether the amounts or timing repeat on other days.",
    "Trace a few recipients to see whether funds meet again."
  ],
  "appears": "Wallet intelligence → Behavioural indicators.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "consolidation",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:consolidation"
  ],
  "title": "Consolidation from many senders",
  "scope": "Counting pattern. Shared destination does not mean shared ownership.",
  "looksLike": "Many addresses send to one wallet, and the wallet then sends the same asset onward.",
  "rule": "At least 5 distinct senders of an asset within 24 hours before an outgoing transfer of that asset.",
  "example": "Invented example (synthetic / illustrative only): 5 addresses each send 0.1 BTC to one wallet between 08:00 and 15:00. At 18:00 the wallet sends 0.49 BTC out.",
  "counterexample": "Only 4 different addresses sent the asset in the 24 hours before. The indicator does not trigger.",
  "ordinary": [
    "A merchant or charity collecting payments.",
    "An exchange sweeping deposit addresses.",
    "One person moving their own funds together."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "Sender addresses are counted, not people. One person can use many addresses.",
    "The outgoing amount is not compared with the amounts received."
  ],
  "nextChecks": [
    "Check how the senders got their funds.",
    "Ask whether any sender is a known victim.",
    "Trace forward from the outgoing transfer."
  ],
  "appears": "Wallet intelligence → Behavioural indicators.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "peel-like-spending",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:peel_chain_like"
  ],
  "title": "Peel-chain-like spending",
  "scope": "Bitcoin-style (UTXO) networks only.",
  "looksLike": "A spend pays a small part to one address and a much larger part to another, again and again.",
  "rule": "UTXO networks only: at least 3 spends with exactly two external outputs where one is less than 10% of the other.",
  "example": "Invented example (synthetic / illustrative only): 3 spends each send two outputs: 0.05 and 4.0 BTC, then 0.08 and 3.9 BTC, then 0.02 and 3.8 BTC.",
  "counterexample": "The smaller output is 0.5 BTC and the larger is 4.0 BTC. 0.5 is more than 10% of 4.0, so that spend does not count.",
  "ordinary": [
    "A service paying one customer at a time and keeping the change.",
    "Ordinary wallet spending where the change is large."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "Change detection is a guess. The large output may not return to the same owner.",
    "The 3 spends do not have to follow each other. The rule does not follow the chain from one spend to the next.",
    "Not applied to account-based networks such as Ethereum or TRON."
  ],
  "nextChecks": [
    "Open each spend and identify the likely change output.",
    "Follow the large output to the next spend.",
    "Check labels on the small outputs."
  ],
  "appears": "Wallet intelligence → Behavioural indicators.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "dormant-activation",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:dormant_activation",
    "monitor:dormant_reactivated"
  ],
  "title": "Dormant wallet active again",
  "scope": "A long quiet period followed by activity.",
  "looksLike": "A wallet shows no transfers for months and then moves funds.",
  "rule": "Indicator: a gap of at least 180 days between two transfers next to each other in the sample. Watch alert: the first new transfer comes at least 90 days after the last one seen (the default; an administrator can set another value, not below 7).",
  "example": "Invented example (synthetic / illustrative only): a wallet last moved funds on 1 January 2030. Its next transfer is on 1 September 2030, 243 days later.",
  "counterexample": "The gap is 100 days. The indicator does not trigger, but the watch alert can with its default of 90 days.",
  "ordinary": [
    "A long-term holder who decides to sell or move.",
    "An owner who recovered an old key.",
    "A wallet used once a year."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "Missing history pages can look like a quiet period.",
    "It does not show that the owner changed."
  ],
  "nextChecks": [
    "Load more history to confirm the gap is real.",
    "See where the first transfer after the gap went.",
    "Compare the date with the events in your case."
  ],
  "appears": "Wallet intelligence → Behavioural indicators. Watchlist and alerts: alert “dormant_reactivated”.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "high-frequency",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:unusual_frequency",
    "monitor:velocity_spike"
  ],
  "title": "Unusually high activity",
  "scope": "Counting pattern only.",
  "looksLike": "A burst of many transfers in a short time.",
  "rule": "Indicator: at least 20 transfers within a rolling 24-hour window. Watch alert: the transfers on one UTC day reach the higher of 20 or 5 times the average active day of the last 30 days, once at least 7 earlier active days exist.",
  "example": "Invented example (synthetic / illustrative only): a watched wallet averaged 3 transfers per active day over 10 earlier days. Today it has 24. The limit is 20, so both rules match.",
  "counterexample": "There are 19 transfers in every 24-hour window. The indicator does not trigger.",
  "ordinary": [
    "A busy exchange, merchant or bot.",
    "A token sale, airdrop claim or market event.",
    "Spam transfers sent by strangers."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "The indicator uses a fixed count, so a busy wallet can always match it.",
    "The count ignores amounts."
  ],
  "nextChecks": [
    "Open the busy window and group transfers by recipient.",
    "Check for token spam.",
    "Compare with the wallet's usual days."
  ],
  "appears": "Wallet intelligence → Behavioural indicators. Watchlist and alerts: alert “velocity_spike”.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "repeated-counterparty",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:repeated_counterparty"
  ],
  "title": "Repeated counterparty",
  "scope": "Shows a repeated relationship between addresses, not between people.",
  "looksLike": "The wallet deals with the same address many times.",
  "rule": "At least 5 transfers with the same counterparty, incoming and outgoing counted together. Up to 10 counterparties are listed.",
  "example": "Invented example (synthetic / illustrative only): a wallet sends to one address 4 times and receives from it 1 time. That is 5 transfers.",
  "counterexample": "4 transfers with one address do not trigger the indicator.",
  "ordinary": [
    "A regular supplier, employer or customer.",
    "The owner's own second wallet.",
    "A service used often."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "Spam and very different amounts count the same as large payments.",
    "It does not show why the transfers happened."
  ],
  "nextChecks": [
    "Check the counterparty's labels.",
    "Compare amounts, dates and direction.",
    "Profile the counterparty."
  ],
  "appears": "Wallet intelligence → Behavioural indicators.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "outsized-transfer",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:high_volume"
  ],
  "title": "Outsized transfer for this wallet",
  "scope": "Compares a wallet with its own history only.",
  "looksLike": "One transfer is far bigger than the wallet's usual transfer of that asset.",
  "rule": "A transfer of at least 10 times the median transfer of the same asset. It needs at least 5 transfers of that asset.",
  "example": "Invented example (synthetic / illustrative only): a wallet's 5 USDT transfers are 90, 100, 100, 110 and 5,000. The median is 100, and 5,000 is more than 10 times that.",
  "counterexample": "The wallet has only 4 transfers of the asset. The rule is not applied.",
  "ordinary": [
    "A house purchase, investment or one-off sale.",
    "Moving savings to a new wallet."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "It is not about money value. A large amount for one wallet can be small for another.",
    "Assets are grouped by symbol, so tokens sharing a symbol are mixed."
  ],
  "nextChecks": [
    "Open the transaction and check the token contract.",
    "Find the source of the funds.",
    "Trace where they went."
  ],
  "appears": "Wallet intelligence → Behavioural indicators.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "possible-layering",
  "group": "Wallet pattern indicators",
  "rules": [
    "behaviour:possible_layering"
  ],
  "title": "Possible layering pattern",
  "scope": "Combination indicator over the retrieved wallet sample; analyst review required.",
  "looksLike": "Funds pass through quickly and are also spread to many addresses.",
  "rule": "possible_layering triggers only when both rapid_movement and splitting trigger in the same sample. Rapid movement requires at least 2 same-asset incoming/outgoing pairs where at least 90% moves out within 60 minutes. Splitting requires at least five distinct recipients in one transaction, or at least five distinct recipients within 60 minutes after an incoming transfer.",
  "example": "Invented example (synthetic / illustrative only): a wallet twice receives 3 ETH and sends 2.9 ETH within 10 minutes. On another day it pays 5 different addresses in one burst.",
  "counterexample": "Two qualifying rapid transfers occur in a sample with no qualifying split. Rapid movement alone does not trigger possible layering.",
  "ordinary": [
    "Exchanges, payroll and DeFi.",
    "Active trading or treasury management."
  ],
  "limitations": [
    "Only the retrieved history is checked. More history can change the result.",
    "The two patterns can happen months apart and involve different funds.",
    "The rule does not infer identity, intent or criminality; analysts must review transactions and alternatives."
  ],
  "nextChecks": [
    "Review the transactions behind each of the two indicators.",
    "Check whether they involve the same funds.",
    "Trace forward from the split."
  ],
  "appears": "Wallet intelligence → Behavioural indicators.",
  "methodology": "behaviour-0.2",
  "sourceLabel": "backend/app/intel/behaviour.py · behaviour-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/behaviour.py"
},
{
  "id": "zero-value-transfer",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:zero_value_transfers",
    "history_flag:zero_value"
  ],
  "title": "Zero-value transfer",
  "scope": "Often used to plant fake entries in a wallet's history.",
  "looksLike": "A transfer that moves an amount of 0.",
  "rule": "Assistant: a token transfer with amount = 0. History flag: any transfer row with amount 0.",
  "example": "Invented example (synthetic / illustrative only): a wallet history shows a transfer of 0 USDT to an address the owner never chose.",
  "counterexample": "A transfer of 0.000001 USDT is not zero. It does not match this rule.",
  "ordinary": [
    "Some contracts create zero-value events in normal use, such as approvals or claims."
  ],
  "limitations": [
    "A stranger can create the entry, so it does not show the wallet owner did anything.",
    "Intent cannot be read from the amount.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Check who signed the transaction.",
    "Compare the address with real recipients.",
    "Do not copy addresses from history."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run. Flagged history rows are left out of traces and the canvas.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "address-poisoning",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:address_poisoning",
    "history_flag:lookalike_address"
  ],
  "title": "Look-alike address (poisoning)",
  "scope": "Exact character comparison. It does not identify who made the address.",
  "looksLike": "A second address that starts and ends like one the wallet really uses.",
  "rule": "Assistant: a counterparty has the same first 4 and last 4 characters as an address this wallet paid an amount above 0, is a different address, and has no positive payment in the retrieved sample. Both transaction references are included. History flag: in one page of history, addresses share first 4 and last 4 characters; the comparison ranks addresses by evidence of payment, absence of empty token transfers, payment count, earliest positive transfer and finally transfer count. Lower-ranked addresses are flagged only when there is a unique top match. A tie at the top flags none.",
  "example": "Invented example (synthetic / illustrative only): a wallet paid 0x12ab…(middle)…89ef 500 USDT. Later 0x12ab…(another middle)…89ef sends it 0 USDT.",
  "counterexample": "Two addresses share the first 4 characters but not the last 4. They do not match.",
  "ordinary": [
    "A chance match of the first and last characters is possible."
  ],
  "limitations": [
    "The history flag's choice of the real address can be wrong.",
    "It does not show that any money was lost.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Compare the two addresses character by character.",
    "Check whether any payment went to the look-alike.",
    "If money went there, trace forward from it."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run. Also a flag on history rows.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "dust",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:dust_transfers",
    "history_flag:dust_token"
  ],
  "title": "Dust deposits",
  "scope": "Tiny amounts alone are weak evidence.",
  "looksLike": "Very small incoming amounts, often several of them.",
  "rule": "Assistant: at least 3 incoming transactions with transfers above 0 and at or below the dust limit of the asset (AVAX 0.0001, BCH 0.00001, BNB 0.00001, BTC 0.00001, DAI 0.01, DOGE 1, ETH 0.00001, LTC 0.0001, MATIC 0.001, POL 0.001, S 0.001, SOL 0.0001, TRX 1, USDC 0.01, USDT 0.01). History flag: an incoming token amount above 0 and below 0.000001.",
  "example": "Invented example (synthetic / illustrative only): a wallet receives 0.005 USDT, 0.002 USDT and 0.001 USDT from unknown addresses.",
  "counterexample": "Only 2 small deposits arrive. The assistant lead does not appear.",
  "ordinary": [
    "Exchange sweeps, faucets, airdrops and leftover change.",
    "Spam or advertising."
  ],
  "limitations": [
    "Assets without a listed limit are not checked by the assistant.",
    "It does not show who sent the dust for what purpose.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Check whether the senders copy a known address.",
    "Avoid spending or replying to the dust without review."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run. Also a flag on history rows.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "token-spoofing",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:token_spoofing",
    "history_flag:unlisted_token_contract"
  ],
  "title": "Token using a known symbol from another contract",
  "scope": "Contract comparison against issuer lists held by AMLPro.",
  "looksLike": "A token named like a well-known one, such as USDT, but issued by a different contract.",
  "rule": "Assistant: a token symbol matches a listed stablecoin or wrapped asset on this network but the contract differs from the listed official one. History flag: the same check against the asset registry.",
  "example": "Invented example (synthetic / illustrative only): a transfer shows 10,000 USDT on Ethereum from a contract that is not the listed USDT contract.",
  "counterexample": "The symbol is not listed for that network. Nothing is said.",
  "ordinary": [
    "Bridged or older versions of a token can use the same symbol."
  ],
  "limitations": [
    "Only listed symbols on listed networks are checked.",
    "A different contract is not proof of a fake.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Check the contract on a block explorer and the issuer's own list.",
    "Do not add the amount to a loss total until checked."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run. Also a flag on history rows.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "lookalike-token-symbol",
  "group": "Token and assistant leads",
  "rules": [
    "history_flag:lookalike_token"
  ],
  "title": "Token symbol with look-alike characters",
  "scope": "Text check on the token symbol.",
  "looksLike": "A symbol that looks normal but contains invisible or foreign look-alike letters.",
  "rule": "The symbol has non-English characters and also either an invisible format character or a mix of English letters and other letters.",
  "example": "Invented example (synthetic / illustrative only): a token shows the symbol USDT, but the third letter is a look-alike letter from another alphabet.",
  "counterexample": "A symbol written only in English letters does not match.",
  "ordinary": [
    "A project may use a non-English name with mixed letters."
  ],
  "limitations": [
    "Only the symbol is checked, not the token name or website.",
    "A fake token with plain letters is not caught by this rule.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Compare the contract with the issuer's list.",
    "Treat links in the token name with care."
  ],
  "appears": "Flag on history rows. Flagged rows are left out of traces, sums and the canvas.",
  "methodology": "history flags",
  "sourceLabel": "backend/app/intel/poisoning.py · history flags",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/poisoning.py"
},
{
  "id": "unsolicited-tokens",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:unsolicited_tokens",
    "history_flag:advert_token"
  ],
  "title": "Unknown tokens received and never sent",
  "scope": "A list of tokens to check, not a finding about the wallet.",
  "looksLike": "Several unfamiliar tokens sit in the wallet and were never moved.",
  "rule": "At least 3 distinct non-official token contracts received and never sent by the wallet. History flag: an incoming token whose name is a web address or an offer, such as \"claim\" or \"visit\".",
  "example": "Invented example (synthetic / illustrative only): a wallet receives 3 tokens named AAA, BBB and CCC and sends none of them.",
  "counterexample": "Only 2 such token contracts were received. The lead does not appear.",
  "ordinary": [
    "Airdrops, rewards and promotions.",
    "Tokens the owner bought and is still holding, if the purchase appears as an incoming transfer."
  ],
  "limitations": [
    "Unknown does not mean harmful.",
    "A later transfer outside the retrieved history is not seen.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Check each contract before anyone interacts with it.",
    "Look for matching approvals."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "exchange-deposit",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:exchange_deposits",
    "monitor:exchange_deposit"
  ],
  "title": "Funds sent to a labelled exchange",
  "scope": "Depends on the label and its source.",
  "looksLike": "The wallet sends funds to an address labelled as an exchange.",
  "rule": "Assistant: a positive outgoing payment to a counterparty with an 'exchange' label. Watch alert: the same, when the label is officially confirmed, independently verified, publicly reported or a community label.",
  "example": "Invented example (synthetic / illustrative only): a wallet sends 3 ETH to an address labelled as an exchange deposit.",
  "counterexample": "The address has no exchange label. The lead does not appear, even if an exchange controls it.",
  "ordinary": [
    "Normal buying, selling or saving at an exchange."
  ],
  "limitations": [
    "Labels can be wrong or old.",
    "The label may name a shared hot wallet, not one customer's deposit address.",
    "Unlabelled exchange addresses are missed."
  ],
  "nextChecks": [
    "Open the label and its source.",
    "Record the transaction hash and time.",
    "Consider a preservation or information request to the exchange."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run. Watchlist and alerts: alert “exchange_deposit”.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "bridge-deposit",
  "group": "Token and assistant leads",
  "rules": [
    "monitor:bridge_deposit"
  ],
  "title": "Funds sent to a labelled bridge",
  "scope": "Depends on the label and its source.",
  "looksLike": "The watched wallet sends funds into a service that moves value to another network.",
  "rule": "An outgoing transfer to an address with a 'bridge' label that is officially confirmed, independently verified, publicly reported or a community label.",
  "example": "Invented example (synthetic / illustrative only): a watched wallet sends 1,000 USDC to a contract labelled as a bridge.",
  "counterexample": "The address has no bridge label. No alert is raised.",
  "ordinary": [
    "Normal use of another network."
  ],
  "limitations": [
    "The alert does not find where the funds arrived.",
    "Unlabelled bridges are missed.",
    "Alerts start after the first check of a watch."
  ],
  "nextChecks": [
    "Find the matching transaction on the destination network.",
    "Use Cross-chain correlation."
  ],
  "appears": "Watchlist and alerts: alert “bridge_deposit”.",
  "methodology": "monitoring rules",
  "sourceLabel": "backend/app/intel/monitoring.py · monitoring rules",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/monitoring.py"
},
{
  "id": "mixer-interaction",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:mixer_interaction"
  ],
  "title": "Contact with a labelled mixer",
  "scope": "Depends on the label and its source.",
  "looksLike": "A transfer to or from an address labelled as a mixing service.",
  "rule": "A positive incoming or outgoing transfer with a counterparty that has a 'mixer' label.",
  "example": "Invented example (synthetic / illustrative only): a wallet sends 1 ETH to an address labelled as a mixer.",
  "counterexample": "The counterparty's own counterparty is a mixer. This lead covers direct transfers only.",
  "ordinary": [
    "Using a mixer for privacy.",
    "A mislabelled or shared contract."
  ],
  "limitations": [
    "Unlabelled mixers are missed.",
    "AMLPro does not trace through a mixer or guess the outputs.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Open the label source.",
    "Note amounts and times.",
    "Run a trace to measure indirect exposure."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "repeated-transfers",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:repeated_transfers"
  ],
  "title": "Same amount sent again and again",
  "scope": "Exact amount matching.",
  "looksLike": "One recipient gets the identical amount several times.",
  "rule": "Same recipient, asset, contract, token ID and exact amount in at least 3 outgoing transactions. Each transaction counts once.",
  "example": "Invented example (synthetic / illustrative only): a wallet sends 250 USDT to one address on 3 different days.",
  "counterexample": "The amounts are 250, 250 and 249. Only 2 are identical, so there is no lead.",
  "ordinary": [
    "Salary, subscription, loan repayment or automated payout."
  ],
  "limitations": [
    "A tiny change in the amount avoids the rule.",
    "It does not show why the payments were made.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Check the dates for a regular schedule.",
    "Ask the sender what the payments are.",
    "Profile the recipient."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "repeated-payout-ratio",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:repeated_payout_ratio"
  ],
  "title": "Repeated two-way payout split",
  "scope": "Shows a fixed proportion, not who receives the money.",
  "looksLike": "Funds are split between two addresses in the same proportion each time.",
  "rule": "Two-recipient splits of one instrument (same transaction, or two transfers within 10 minutes using timestamps with offsets) with the same whole-number percentage share, at least 3 times.",
  "example": "Invented example (synthetic / illustrative only): 3 times a wallet pays two addresses 80 and 20, then 160 and 40, then 40 and 10 USDT. Each is 80/20.",
  "counterexample": "Only 2 splits show the same share. There is no lead.",
  "ordinary": [
    "A fee split by a payment processor or marketplace.",
    "Rounding that happens to match."
  ],
  "limitations": [
    "The percentage is rounded to a whole number.",
    "Three or more payments close together may not be grouped.",
    "Similar splits do not prove the recipients are connected."
  ],
  "nextChecks": [
    "Open each pair of transactions.",
    "Check labels on both recipients.",
    "Trace each share forward."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run. Also shown in Scam network analysis for shared destinations.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "possible-laundering-path",
  "group": "Token and assistant leads",
  "rules": [
    "assistant:possible_laundering_path"
  ],
  "title": "Possible laundering path",
  "scope": "A combination lead. It is not a finding of laundering.",
  "looksLike": "The layering-like pattern appears and the wallet also touches an exchange or mixer.",
  "rule": "The behaviour indicator 'possible_layering' triggered AND at least one outgoing transfer to a labelled exchange or a labelled mixer.",
  "example": "Invented example (synthetic / illustrative only): a wallet matches possible layering and also sends 2 ETH to an address labelled as an exchange.",
  "counterexample": "Possible layering triggers but no exchange or mixer is labelled among the counterparties. There is no lead.",
  "ordinary": [
    "Active trading, market making or treasury management."
  ],
  "limitations": [
    "It does not check that the same funds took both steps.",
    "It depends on labels.",
    "Only the retrieved history is checked. More history can change the result."
  ],
  "nextChecks": [
    "Follow the funds transaction by transaction.",
    "Record other explanations.",
    "Do not report it as a conclusion without that review."
  ],
  "appears": "Wallet intelligence → Investigation assistant; also in a case assistant run.",
  "methodology": "assistant-0.2",
  "sourceLabel": "backend/app/intel/assistant.py · assistant-0.2",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/assistant.py"
},
{
  "id": "threshold-clustering",
  "group": "Watched-wallet alerts",
  "rules": [
    "monitor:possible_structuring"
  ],
  "title": "Several transfers just under your threshold (structuring-like)",
  "scope": "Transfer-pattern heuristic only; it is not a legal or regulatory structuring classification.",
  "looksLike": "Several transfers, each a little below the amount you chose to be alerted about.",
  "rule": "In one check of a watched wallet: at least 3 transfers, same direction and same asset, each at least 80% and below 100% of the watch's large-transfer threshold.",
  "example": "Invented example (synthetic / illustrative only): the threshold is 10,000 USDT. One check finds outgoing transfers of 9,000, 9,500 and 9,900 USDT.",
  "counterexample": "The transfers are 7,900, 9,500 and 9,900. Only 2 are in the band, so there is no alert.",
  "ordinary": [
    "Regular invoices or instalments of similar size.",
    "Limits set by a wallet or service."
  ],
  "limitations": [
    "No threshold on the watch means no check.",
    "Transfers split across two checks are not added together.",
    "The threshold is your own setting, not a legal limit."
  ],
  "nextChecks": [
    "Open each transaction.",
    "Compare recipients and timing.",
    "Widen the history to see whether it repeats."
  ],
  "appears": "Watchlist and alerts: alert “possible_structuring”.",
  "methodology": "monitoring behaviour rules",
  "sourceLabel": "backend/app/intel/monitor_behaviour.py · monitoring behaviour rules",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/monitor_behaviour.py"
},
{
  "id": "circular-flow",
  "group": "Watched-wallet alerts",
  "rules": [
    "monitor:circular_flow"
  ],
  "title": "Funds that come back (round trip)",
  "scope": "Direct round trips, and loops through two other addresses.",
  "looksLike": "The watched wallet sends funds and about the same amount returns, from that address or through one more.",
  "rule": "90% to 110% of an outgoing transfer returns in the same asset within 24 hours, from the same address or through two other addresses in a possible time order. Labelled services are left out. A window with more than 20 later transfers is skipped.",
  "example": "Invented example (synthetic / illustrative only): a watched wallet sends 50 ETH to one address. 6 hours later that address sends 49 ETH back.",
  "counterexample": "Only 40 of 50 ETH returns. That is 80%, so there is no alert.",
  "ordinary": [
    "A refund, a cancelled payment or a short loan.",
    "A test transfer between the owner's wallets."
  ],
  "limitations": [
    "Loops through more than two other addresses are not found. Use a trace.",
    "For a loop, one page of history is read for at most 3 addresses per check. What was not read stays unknown.",
    "The watch must cover both directions and the asset.",
    "It does not show the same funds came back."
  ],
  "nextChecks": [
    "Open both transactions.",
    "Ask what the payment was for.",
    "Trace from the recipient."
  ],
  "appears": "Watchlist and alerts: alert “circular_flow”.",
  "methodology": "monitoring behaviour rules",
  "sourceLabel": "backend/app/intel/monitor_behaviour.py · monitoring behaviour rules",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/monitor_behaviour.py"
},
{
  "id": "coordinated-wallets",
  "group": "Watched-wallet alerts",
  "rules": [
    "monitor:coordinated_wallets"
  ],
  "title": "Several watched wallets using one address",
  "scope": "Compares only the wallets one investigator watches.",
  "looksLike": "Different watched wallets pay, or are paid by, the same address at about the same time.",
  "rule": "At least 3 wallets the same investigator watches sent to, or received from, one address within 24 hours. Labelled services and your own watched wallets are left out.",
  "example": "Invented example (synthetic / illustrative only): 3 watched wallets each send funds to one unlabelled address on the same afternoon.",
  "counterexample": "Only 2 watched wallets use the address. There is no alert.",
  "ordinary": [
    "A popular merchant or service that is not labelled.",
    "A payment all of them were asked to make, such as a shared bill."
  ],
  "limitations": [
    "Wallets you do not watch are not counted.",
    "A shared address does not prove the wallets are linked.",
    "Only one alert per group each day."
  ],
  "nextChecks": [
    "Check the address's labels and history.",
    "Ask wallet owners why they paid it.",
    "Run Scam network analysis."
  ],
  "appears": "Watchlist and alerts: alert “coordinated_wallets”.",
  "methodology": "monitoring behaviour rules",
  "sourceLabel": "backend/app/intel/monitor_behaviour.py · monitoring behaviour rules",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/monitor_behaviour.py"
},
{
  "id": "correlated-alerts",
  "group": "Watched-wallet alerts",
  "rules": [
    "monitor:correlated_alerts"
  ],
  "title": "Several different alerts at once",
  "scope": "A grouping of other alerts, not a new observation.",
  "looksLike": "One watched wallet raises several kinds of alert close together.",
  "rule": "At least 3 different medium-or-higher alert types on the wallet within 1 hour. Coverage-gap alerts do not count.",
  "example": "Invented example (synthetic / illustrative only): within 40 minutes a wallet raises a pass-through alert, an exchange deposit alert and a dormant alert.",
  "counterexample": "The alerts are of only 2 types. There is no grouped alert.",
  "ordinary": [
    "One ordinary transaction can match several rules."
  ],
  "limitations": [
    "It adds no new evidence.",
    "The hour is measured by when alerts were raised, not when transfers happened.",
    "Low-severity alerts do not count."
  ],
  "nextChecks": [
    "Review each alert on its own.",
    "Check whether they come from one transaction."
  ],
  "appears": "Watchlist and alerts: alert “correlated_alerts”.",
  "methodology": "monitoring behaviour rules",
  "sourceLabel": "backend/app/intel/monitor_behaviour.py · monitoring behaviour rules",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/monitor_behaviour.py"
},
{
  "id": "scam-network",
  "group": "Traces and workflows",
  "rules": [],
  "title": "Scam network: shared destinations",
  "scope": "Trace-based investigation heuristic; shared destinations are not identity links.",
  "looksLike": "Funds from different victim wallets reach the same address.",
  "rule": "For 2–10 victim wallets on one network, AMLPro forward-traces each and reports a destination reached by two or more victims with each observed path. Confidence is Medium only for an unlabelled first-hop destination reached by at least three victims; otherwise Low. Labelled services remain Low.",
  "example": "Invented example (synthetic / illustrative only): traces from 3 victim wallets each reach one unlabelled address in 1 hop.",
  "counterexample": "Two paths from the same victim wallet reach one address. Without a second victim wallet reaching it, the address does not qualify as a shared destination.",
  "ordinary": [
    "A shared exchange, bridge or merchant address.",
    "Coincidental use of the same intermediary."
  ],
  "limitations": [
    "Exchange, bridge, DeFi, custodian and merchant addresses may serve unrelated users.",
    "Trace truncation, provider history gaps and failed retrievals can hide paths.",
    "Shared destinations or payout patterns do not prove common ownership or intent."
  ],
  "nextChecks": [
    "Review every path and its transactions.",
    "Check labels on the destination.",
    "Look for a repeated payout split."
  ],
  "appears": "Scam network analysis page.",
  "methodology": "scam-network-0.1",
  "sourceLabel": "docs/SCAM_NETWORK.md · scam-network-0.1",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/docs/SCAM_NETWORK.md"
},
{
  "id": "ransomware",
  "group": "Traces and workflows",
  "rules": [],
  "title": "Ransomware payment workflow",
  "scope": "Investigation workflow only; AMLPro has no dedicated ransomware detector.",
  "looksLike": "A victim paid an address given in a ransom demand.",
  "rule": "No automatic rule. Screen the supplied ransom addresses against sanctions data. Trace the payment forward 2–4 hops and review consolidation, exchange deposits, mixers and bridges. Preserve the payment transaction, screening result with dataset version and trace report. Behavioural indicators are not a ransomware classification.",
  "example": "Invented example (synthetic / illustrative only): a victim reports paying 0.5 BTC. The investigator confirms the transaction, screens the address and traces 2 hops.",
  "counterexample": "The transaction shows a different recipient from the ransom note. Record the mismatch and verify the network and payment details before linking the transfer to the demand.",
  "ordinary": [
    "The payment may be a test, a refund or an unrelated transfer."
  ],
  "limitations": [
    "A supplied address or note is an investigative lead, not proof of operator identity.",
    "Sanctions conclusions require an exact supported list match and fresh data.",
    "Provider coverage, internal transfers and historical indexing may be incomplete."
  ],
  "nextChecks": [
    "Confirm the payment details with the victim.",
    "Check sourced labels.",
    "Add the addresses to the Watchlist."
  ],
  "appears": "Investigation workflows (Ransomware), Screening and Auto trace.",
  "methodology": "playbook: ransomware",
  "sourceLabel": "backend/app/intel/playbooks.py · playbook: ransomware",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/playbooks.py"
},
{
  "id": "trace-stops",
  "group": "Traces and workflows",
  "rules": [
    "trace:risk_endpoint",
    "trace:mint_or_burn",
    "trace:mixer",
    "trace:bridge",
    "trace:service",
    "trace:history_unavailable",
    "trace:hop_limit",
    "trace:budget",
    "trace:not_moved_complete",
    "trace:not_moved_partial"
  ],
  "title": "Why a trace stops",
  "scope": "Explains the trace. It does not show where funds finally are.",
  "looksLike": "A traced path ends at an address.",
  "rule": "Each endpoint gets the first reason that fits: sanctioned or high-risk address (risk endpoint); mint or burn address (tokens created or destroyed, no wallet to follow); mixer label; bridge label; service label (exchange, custodian, DeFi, merchant or gambling); history unavailable; hop limit; trace budget; no onward transfer in the full history read; no onward transfer in the part of history read.",
  "example": "Invented example (synthetic / illustrative only): a 2-hop trace ends at 3 addresses: 1 labelled exchange, 1 at the hop limit and 1 whose history could not be read.",
  "counterexample": "An address with an onward transfer in the trace is not an endpoint.",
  "ordinary": [
    "Funds may simply still be held at the last address."
  ],
  "limitations": [
    "Limits and missing history can end a path early.",
    "Labels can be missing or wrong.",
    "A service's internal records are not on the blockchain."
  ],
  "nextChecks": [
    "Trace again from a hop-limit or budget endpoint.",
    "Retry unreadable histories.",
    "Send requests to services where appropriate."
  ],
  "appears": "Auto trace → Why the trace stops.",
  "methodology": "dead-end reasons",
  "sourceLabel": "backend/app/intel/dead_ends.py · dead-end reasons",
  "sourceUrl": "https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/backend/app/intel/dead_ends.py"
}
];

  function typologyHtml(item) {
    const lines = values => '<ul style="margin:6px 0 10px 18px;padding:0">' + (values || []).map(value => '<li>' + e(value) + '</li>').join('') + '</ul>';
    const part = (heading, text) => '<h3>' + heading + '</h3><p>' + e(text) + '</p>';
    const source = String(item.sourceUrl || '').startsWith('https://github.com/mukesh-AmlPro/crypto-investigation-engine/blob/main/')
      ? '<a href="' + e(item.sourceUrl) + '" target="_blank" rel="noopener noreferrer">' + e(item.sourceLabel) + '</a>'
      : e(item.sourceLabel || 'Source unavailable');
    return '<div style="overflow-wrap:anywhere"><button class="btn secondary" type="button" data-typology-back="' + e(item.id) + '">← Back to list</button>' +
      '<h2 id="pbTypologyTitle" tabindex="-1">' + e(item.title) + '</h2>' +
      '<p class="notice">' + e(item.scope) + '</p>' +
      part('What it looks like', item.looksLike) +
      part('Rule or workflow', item.rule) +
      part('Example', item.example) +
      part('Counterexample (illustrative)', item.counterexample) +
      '<h3>Ordinary explanations</h3>' + lines(item.ordinary) +
      '<h3>Known limitations</h3>' + lines(item.limitations) +
      '<h3>What to check next</h3>' + lines(item.nextChecks) +
      part('Where it appears in AMLPro', item.appears) +
      '<h3>Method and source</h3><p class="hint">' + e(item.methodology) + ' · ' + source + '</p>' +
      '<p class="hint">These patterns and workflows are leads for human investigation. They do not establish identity, ownership, intent or guilt.</p></div>';
  }
  function typologyListHtml() {
    let group = '';
    return TYPOLOGY_LIBRARY.map(item => {
      const heading = item.group !== group ? '<h3 style="margin:8px 0 0">' + e(group = item.group) + '</h3>' : '';
      return heading + '<button class="btn secondary" type="button" data-typology="' + e(item.id) +
        '" style="text-align:left;white-space:normal;min-width:0;overflow-wrap:anywhere"><b>' + e(item.title) + '</b><br><span class="hint">' + e(item.scope) + '</span></button>';
    }).join('');
  }
  function renderTypologyList() {
    $('pbList').innerHTML = typologyListHtml();
    $('pbDetail').innerHTML = '<p class="hint">Choose a typology to read its rule, example and limits. No live wallet is analysed here.</p>';
    $('pbCaseRow').classList.add('hidden');
    $('pbMessage').classList.add('hidden');
  }
  // Below the list on narrow screens, so move focus (and the view) to the opened entry and back again.
  function openTypology(id) {
    const item = TYPOLOGY_LIBRARY.find(x => x.id === id);
    if (!item) return;
    $('pbDetail').innerHTML = typologyHtml(item);
    for (const button of $('pbList').querySelectorAll('[data-typology]')) {
      if (button.dataset.typology === id) button.setAttribute('aria-current', 'true');
      else button.removeAttribute('aria-current');
    }
    $('pbTypologyTitle').focus();
  }
  function backToList(id) {
    const button = Array.from($('pbList').querySelectorAll('[data-typology]')).find(x => x.dataset.typology === id);
    if (button) button.focus();
  }
  function ensureModeControls() {
    if ($('pbPlaybookMode')) return;
    const listBox = $('pbList'), host = listBox && listBox.parentElement;
    if (!host) return;
    const row = document.createElement('div'); row.className = 'formrow'; row.style.marginBottom = '12px';
    row.innerHTML = '<button id="pbPlaybookMode" class="btn secondary" type="button" aria-pressed="true">Investigation workflows</button>' +
      '<button id="pbTypologyMode" class="btn secondary" type="button" aria-pressed="false">Typology library</button>';
    host.insertBefore(row, listBox);
    $('pbPlaybookMode').addEventListener('click', () => setMode('playbooks'));
    $('pbTypologyMode').addEventListener('click', () => setMode('typologies'));
  }
  function setMode(mode) {
    ensureModeControls();
    const typologies = mode === 'typologies';
    $('pbPlaybookMode').setAttribute('aria-pressed', String(!typologies));
    $('pbTypologyMode').setAttribute('aria-pressed', String(typologies));
    listVersion++;
    clearSelection();
    if (typologies) renderTypologyList();
    else loadList();
  }

  async function loadList() {
    const version = ++listVersion;
    try {
      if ($('pbTypologyMode') && $('pbTypologyMode').getAttribute('aria-pressed') === 'true') return;
      const d = await api('/api/v1/intel/playbooks');
      if (version !== listVersion) return;
      $('pbList').innerHTML = d.items.map(p => `<button class="btn secondary" type="button" data-pb="${e(p.id)}" style="text-align:left">` +
        `<b>${e(p.title)}</b><br><span class="hint">${e(p.objective)}</span></button>`).join('');
    } catch (err) { if (version === listVersion) $('pbList').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function show(id) {
    clearSelection();
    const version = selectionVersion;
    try {
      if ($('pbTypologyMode') && $('pbTypologyMode').getAttribute('aria-pressed') === 'true') return;
      const p = await api('/api/v1/intel/playbooks/' + encodeURIComponent(id));
      if (version !== selectionVersion) return;
      $('pbDetail').innerHTML = `<h2 style="margin-top:0">${e(p.title)}</h2><p><b>Objective:</b> ${e(p.objective)}</p>` +
        `<p><b>Required information</b></p>${list(p.required_information)}` +
        `<p><b>Suggested workflow</b></p><ol style="margin:6px 0 10px 18px;padding:0">${p.workflow.map(w => `<li>${e(w)}</li>`).join('')}</ol>` +
        `<p><b>Relevant AMLPro tools:</b> ${e(p.relevant_tools.join(', '))}</p>` +
        `<p><b>Evidence checklist</b></p>${list(p.evidence_checklist)}` +
        `<p><b>Known limitations</b></p>${list(p.known_limitations)}` +
        `<p><b>Final findings section</b></p>${list(p.findings_template)}`;
      const cases = await api('/api/v1/cases?limit=200');
      if (version !== selectionVersion) return;
      const open = cases.items.filter(c => c.status !== 'closed');
      $('pbCase').innerHTML = open.length ? open.map(c => `<option value="${e(c.id)}">${e(c.id)} · ${e(c.title)}</option>`).join('')
        : '<option value="">No open cases — create one under Cases</option>';
      current = p;
      $('pbCaseRow').classList.remove('hidden');
      $('pbAdd').disabled = !open.length;
    } catch (err) { if (version === selectionVersion) $('pbDetail').innerHTML = `<div class="message error">${e(err.message)}</div>`; }
  }

  async function addToCase() {
    const caseId = $('pbCase').value, button = $('pbAdd'), playbook = current;
    if (!playbook || !caseId || button.disabled) return;
    button.disabled = true;
    try {
      await api(`/api/v1/intel/playbooks/${encodeURIComponent(playbook.id)}/cases/${encodeURIComponent(caseId)}`, {method: 'POST'});
      if (current === playbook) msg($('pbMessage'), `The ${playbook.title} checklist was added to case ${caseId} as a note.`, 'success');
    } catch (err) {
      if (current === playbook) msg($('pbMessage'), err.message, 'error');
    } finally {
      if (current === playbook) button.disabled = false;
    }
  }

  document.addEventListener('DOMContentLoaded', () => {
    ensureModeControls();
    $('pbList').addEventListener('click', ev => {
      const t = ev.target.closest('[data-typology]');
      if (t) { openTypology(t.dataset.typology); return; }
      const b = ev.target.closest('[data-pb]'); if (b) show(b.dataset.pb);
    });
    $('pbDetail').addEventListener('click', ev => {
      const back = ev.target.closest('[data-typology-back]'); if (back) backToList(back.dataset.typologyBack);
    });
    $('pbAdd').addEventListener('click', addToCase);
    const onPage = () => { if ((location.hash || '').slice(1) === 'playbooks' && signedInUser) loadList(); };
    window.addEventListener('hashchange', onPage);
    const wait = setInterval(() => { if (signedInUser) { clearInterval(wait); onPage(); } }, 500);
  });
  globalThis.playbooksUx = {typologyHtml, typologyListHtml, openTypology, backToList, TYPOLOGY_LIBRARY};
})();

(function (root, factory) {
  'use strict';
  const api = factory();
  if (typeof module === 'object' && module.exports) module.exports = api;
  if (root && root.document) api.mount(root.document, root);
})(typeof window !== 'undefined' ? window : globalThis, function () {
  'use strict';

  const EXAMPLES = Object.freeze([
    {
      id: 'euler-2023-first-exploit',
      incident: 'Euler Finance V1 exploit',
      title: 'First reported exploit transaction',
      network: 'ethereum',
      txHash: '0xc310a0affe2169d1f6feec1c63dbc7f7c62a887fa48795d327d4d2da2d6b111d',
      transactionDate: '2023-03-13',
      description: 'Euler Labs reports this as the first exploit transaction, which removed approximately $8.8 million in assets from the protocol.',
      relevance: 'Review the contract call, transaction receipt and token movements as an entry point to a multi-transaction incident trace.',
      sourceName: 'Euler Labs incident analysis',
      hashSourceName: 'Euler Labs incident analysis',
      hashSourceUrl: 'https://euler.finance/blog/war-peace-behind-the-scenes-of-eulers-240m-exploit-recovery',
      sourceUrl: 'https://euler.finance/blog/war-peace-behind-the-scenes-of-eulers-240m-exploit-recovery',
      transactionUrl: 'https://etherscan.io/tx/0xc310a0affe2169d1f6feec1c63dbc7f7c62a887fa48795d327d4d2da2d6b111d',
      limitations: 'The transaction is selected from Euler Labs’ retrospective account. The example does not establish the identity, ownership or intent of any address. Asset valuations are contemporaneous estimates reported by Euler Labs.'
    },
    {
      id: 'ronin-bridge-eth-withdrawal',
      incident: 'Ronin Bridge security incident',
      title: 'Ethereum withdrawal transaction (ETH)',
      network: 'ethereum',
      txHash: '0xc28fad5e8d5e0ce6a2eaf67b6687be5d58113e16be590824d6cfa1a94467d0b7',
      transactionDate: '2022-03-23',
      description: 'One of two Ethereum withdrawal transactions associated with the Ronin Bridge security incident; this transaction records the ETH withdrawal.',
      relevance: 'Compare bridge contract interaction and resulting transfers with the companion USDC withdrawal example.',
      sourceName: 'Ronin Bridge recovery update',
      hashSourceName: 'SharkTeam transaction analysis',
      hashSourceUrl: 'https://www.sharkteam.org/report/analysis/20220330001A_en.pdf',
      sourceUrl: 'https://blog.roninchain.com/p/the-ronin-bridge-is-open-',
      transactionUrl: 'https://etherscan.io/tx/0xc28fad5e8d5e0ce6a2eaf67b6687be5d58113e16be590824d6cfa1a94467d0b7',
      limitations: 'This is an Ethereum transaction related to the Ronin incident; it does not expose Ronin-chain activity. The Ethereum transaction timestamp is March 23, 2022. Ronin’s June 2022 recovery update describes the funds as drained on March 29, so this collection distinguishes transaction time from the incident disclosure and notes that the published date descriptions differ. No real-world identity or attribution is asserted.'
    },
    {
      id: 'ronin-bridge-usdc-withdrawal',
      incident: 'Ronin Bridge security incident',
      title: 'Ethereum withdrawal transaction (USDC)',
      network: 'ethereum',
      txHash: '0xed2c72ef1a552ddaec6dd1f5cddf0b59a8f37f82bdda5257d9c7c37db7bb9b08',
      transactionDate: '2022-03-23',
      description: 'The companion Ethereum withdrawal transaction associated with the Ronin Bridge security incident; this transaction records the USDC withdrawal.',
      relevance: 'Compare the sequence and token-specific evidence alongside the ETH withdrawal transaction.',
      sourceName: 'Ronin Bridge recovery update',
      hashSourceName: 'SharkTeam transaction analysis',
      hashSourceUrl: 'https://www.sharkteam.org/report/analysis/20220330001A_en.pdf',
      sourceUrl: 'https://blog.roninchain.com/p/the-ronin-bridge-is-open-',
      transactionUrl: 'https://etherscan.io/tx/0xed2c72ef1a552ddaec6dd1f5cddf0b59a8f37f82bdda5257d9c7c37db7bb9b08',
      limitations: 'This is an Ethereum transaction related to the Ronin incident; it does not expose Ronin-chain activity. The Ethereum transaction timestamp is March 23, 2022. Ronin’s June 2022 recovery update describes the funds as drained on March 29, so this collection distinguishes transaction time from the incident disclosure and notes that the published date descriptions differ. No real-world identity or attribution is asserted.'
    }
  ]);

  function safeHttpsUrl(value) {
    try {
      const url = new URL(value);
      return url.protocol === 'https:' && Boolean(url.hostname);
    } catch {
      return false;
    }
  }

  function validateExample(example) {
    if (!example || typeof example !== 'object') return 'Example record is invalid.';
    for (const field of ['id', 'incident', 'title', 'network', 'txHash', 'description', 'relevance', 'limitations', 'sourceName', 'sourceUrl', 'hashSourceName', 'hashSourceUrl', 'transactionUrl']) {
      if (typeof example[field] !== 'string' || !example[field].trim()) return 'Required metadata is missing: ' + field + '.';
    }
    if (!/^0x[0-9a-f]{64}$/i.test(example.txHash)) return 'Transaction hash is not a valid EVM hash.';
    if (!safeHttpsUrl(example.sourceUrl) || !safeHttpsUrl(example.hashSourceUrl) || !safeHttpsUrl(example.transactionUrl)) return 'Source links must use HTTPS.';
    if (example.transactionDate != null && !/^\d{4}-\d{2}-\d{2}$/.test(example.transactionDate)) return 'Transaction date must use YYYY-MM-DD.';
    return '';
  }

  function openExample(example, supportedNetworks, openTransaction) {
    const problem = validateExample(example);
    if (problem) throw new Error(problem);
    if (!EXAMPLES.some(item => item.id === example.id && item.network === example.network && item.txHash.toLowerCase() === example.txHash.toLowerCase())) {
      throw new Error('Unknown incident example or transaction hash.');
    }
    if (!Array.isArray(supportedNetworks) || !supportedNetworks.includes(example.network)) {
      throw new Error('This example uses an unsupported network in the current Explorer.');
    }
    if (typeof openTransaction !== 'function') throw new Error('Transaction investigation is unavailable.');
    openTransaction(example.network, example.txHash);
    return true;
  }

  function element(doc, name, className, text) {
    const node = doc.createElement(name);
    if (className) node.className = className;
    if (text != null) node.textContent = text;
    return node;
  }

  function mount(doc, win) {
    const transactionPage = doc.querySelector('.page[data-page="transaction"]');
    const form = doc.getElementById('txForm');
    if (!transactionPage || !form) return false;
    if (doc.getElementById('incidentExamples')) return true;

    const panel = element(doc, 'section', 'card mt');
    panel.id = 'incidentExamples';
    const head = element(doc, 'div', 'sectionhead');
    const heading = element(doc, 'div');
    heading.appendChild(element(doc, 'h2', '', 'Documented incident examples'));
    heading.appendChild(element(doc, 'small', '', 'Curated educational examples with source provenance. Examples are not proof of criminal conduct.'));
    head.appendChild(heading);
    panel.appendChild(head);
    const notice = element(doc, 'p', 'notice', 'These examples are for investigation practice. AMLPro does not infer identity, culpability or risk from inclusion in this collection. Verify the linked sources and blockchain evidence independently.');
    panel.appendChild(notice);
    const list = element(doc, 'div', 'grid');
    list.id = 'incidentExampleList';
    panel.appendChild(list);
    const state = element(doc, 'p', 'hint', 'Loading curated incident examples…');
    state.setAttribute('role', 'status');
    panel.appendChild(state);
    form.closest('.card').insertAdjacentElement('afterend', panel);

    function render() {
      try {
        list.replaceChildren();
        if (!Array.isArray(EXAMPLES) || EXAMPLES.length === 0) {
          state.className = 'empty';
          state.textContent = 'No curated incident examples are available.';
          return;
        }
        state.textContent = '';
        state.className = 'hint';
        for (const item of EXAMPLES) {
          const problem = validateExample(item);
          const card = element(doc, 'article', 'card');
          card.appendChild(element(doc, 'h3', '', item.title || 'Incident example'));
          card.appendChild(element(doc, 'p', 'hint', item.incident + ' · ' + item.network + (item.transactionDate ? ' · Transaction date ' + item.transactionDate : '')));
          card.appendChild(element(doc, 'p', '', item.description || ''));
          card.appendChild(element(doc, 'p', 'hint', 'Investigation relevance: ' + (item.relevance || 'Not specified.')));
          card.appendChild(element(doc, 'p', 'hint', 'Limitations: ' + (item.limitations || 'Not specified.')));
          const links = element(doc, 'p', 'formrow');
          if (safeHttpsUrl(item.sourceUrl)) {
            const source = element(doc, 'a', 'btn secondary', 'Incident source: ' + item.sourceName);
            source.href = item.sourceUrl;
            source.target = '_blank';
            source.rel = 'noopener noreferrer';
            links.appendChild(source);
          } else {
            links.appendChild(element(doc, 'span', 'hint', 'Source link unavailable or invalid.'));
          }
          if (safeHttpsUrl(item.hashSourceUrl)) {
            const hashSource = element(doc, 'a', 'btn secondary', 'Hash reference: ' + item.hashSourceName);
            hashSource.href = item.hashSourceUrl;
            hashSource.target = '_blank';
            hashSource.rel = 'noopener noreferrer';
            links.appendChild(hashSource);
          }
          if (safeHttpsUrl(item.transactionUrl)) {
            const explorer = element(doc, 'a', 'btn secondary', 'Public transaction record');
            explorer.href = item.transactionUrl;
            explorer.target = '_blank';
            explorer.rel = 'noopener noreferrer';
            links.appendChild(explorer);
          }
          card.appendChild(links);
          const button = element(doc, 'button', 'btn', problem ? 'Example unavailable' : 'Open in transaction investigation');
          button.type = 'button';
          button.disabled = Boolean(problem);
          button.addEventListener('click', () => {
            try {
              const select = doc.getElementById('txNetwork');
              const networks = select ? Array.from(select.options).map(option => option.value) : [];
              openExample(item, networks, win.investigateTx);
            } catch (error) {
              state.className = 'message error';
              state.textContent = error.message;
            }
          });
          card.appendChild(button);
          list.appendChild(card);
        }
      } catch {
        state.className = 'message error';
        state.textContent = 'Incident examples could not be displayed. Transaction investigation remains available above.';
      }
    }

    Promise.resolve().then(render);
    return true;
  }

  return { EXAMPLES, safeHttpsUrl, validateExample, openExample, mount };
});

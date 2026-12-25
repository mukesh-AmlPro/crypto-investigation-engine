// AMLPro S12.10.01: a guided demo on invented data. No request is made and nothing is stored. The case is the first sample report.
'use strict';
(function () {
  const e = s => String(s ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
  const A = 'Victim', B = 'First receiver', C = 'Second wallet', D = 'Sample Exchange deposit', F = 'Branch without records';
  // good: what an investigator would do. Every answer explains itself; a wrong turn is never a dead end.
  const STEPS = [
    {title: 'Read the report', text: 'A person writes: "I signed something on a website. Four minutes later 2.50 ETH were gone." What do you look at first?', flow: [A],
      choices: [{text: 'The transaction that took the money', good: true, say: 'Right. The transaction shows time, amount and receiver. You can check it, and everything else starts from it.'},
        {text: 'The name of the person who did it', say: 'A blockchain shows addresses, not names. A name can only come later, for example from an exchange, through the proper channel.'},
        {text: 'A service that promises to get the money back', say: 'Be careful: offers to recover crypto for a fee are a common second scam.'}]},
    {title: 'Look at the first receiver', text: `2.50 ETH went from the ${A} to the ${B}. It has no label and is on no list that was checked. What does that tell you?`, flow: [A, '2.50 ETH', B],
      choices: [{text: 'The wallet is safe', say: 'No. "Not listed" only means that no list names it. New wallets of criminals are on no list.'},
        {text: 'Nothing yet about who controls it', good: true, say: 'Right. A missing label is missing knowledge, not a good result.'}, {text: 'It belongs to the website', say: 'That is possible, but nothing here shows it. Write it down as an open question.'}]},
    {title: 'Follow the money', text: `The ${B} sent 2.38 ETH to a ${C} seven minutes later. From there 1.80 ETH and 0.56 ETH went to two places. Which way do you follow?`, flow: [A, '2.50 ETH', B, '2.38 ETH', C],
      choices: [{text: 'Only the larger amount', say: 'It is a good start, but the smaller part is somebody\'s money too. If you leave it out, the report must say so.'}, {text: 'Both, and note where a trail ends', good: true, say: 'Right. A report is only honest when it also names what could not be followed.'},
        {text: 'Neither, the money is gone', say: 'Not yet. Money that reaches an exchange can sometimes be held if somebody asks quickly.'}]},
    {title: 'Read the two ends', text: `1.80 ETH reached a deposit address of an invented exchange. The other 0.56 ETH reached a wallet whose history could not be read. How do you describe the second one?`, flow: [C, '1.80 ETH', D, '0.56 ETH', F],
      choices: [{text: '"The money stopped here"', say: 'You do not know that. The records ended, which is not the same as the money staying.'}, {text: '"Not followed further, records missing"', good: true, say: 'Right. The gap is named and nothing is guessed.'},
        {text: 'Leave it out, it is confusing', say: 'A reader would then believe that the whole amount is explained.'}]},
    {title: 'Decide what to do', text: 'The deposit address is the best lead. What is the next step?', flow: [D],
      choices: [{text: 'Prepare a request to the exchange to keep its records, through the police or a lawyer', good: true, say: 'Right. The exchange may know the account. AMLPro prepares the text; people send it.'},
        {text: 'Publish the address as a criminal', say: 'The address belongs to an exchange and is used for one customer. You could accuse the wrong person.'}, {text: 'Send a small amount there to test it', say: 'Never send money to an address under investigation. AMLPro only reads.'}]},
    {title: 'Write the report', text: 'Which sentence belongs under "confirmed"?', flow: [A, '2.50 ETH', B, '2.38 ETH', C, '1.80 ETH', D],
      choices: [{text: '"2.50 ETH left the wallet after an approval was signed"', good: true, say: 'Right. The transaction proves it. Opinions and open questions get their own place in the report.'},
        {text: '"The thief lives in another country"', say: 'Nothing in this case shows it.'}, {text: '"The money will be returned"', say: 'Nobody can promise that.'}]}
  ];
  const start = () => ({step: 0, answers: STEPS.map(() => null)});
  function act(state, what, value) {
    const s = {step: state.step, answers: [...state.answers]};
    if (what === 'answer' && s.step < STEPS.length && STEPS[s.step].choices[value]) s.answers[s.step] = value;
    if (what === 'next' && s.step < STEPS.length && s.answers[s.step] !== null) s.step++;
    if (what === 'back' && s.step > 0) s.step--;
    return what === 'again' ? start() : s;
  }
  function html(state) {
    const label = '<p class="muted"><b>DEMO, NOT A REAL CASE</b></p>';
    if (state.step >= STEPS.length) {
      const good = STEPS.filter((s, i) => state.answers[i] !== null && s.choices[state.answers[i]].good).length;
      return `${label}<h2 tabindex="-1" style="border:0;margin-top:0">Your case is written</h2><p>You chose the investigator's way in ${good} of ${STEPS.length} steps. This is how the same invented case looks as a report:</p><p><a class="btn" href="/dashboard/samples/approval-phishing.pdf" download>Sample report (PDF)</a></p>` +
        `<ul>${STEPS.map((s, i) => `<li><b>${e(s.title)}:</b> ${e(s.choices.find(c => c.good).text)}${state.answers[i] !== null && !s.choices[state.answers[i]].good ? ` <span class="muted">(you chose: ${e(s.choices[state.answers[i]].text)})</span>` : ''}</li>`).join('')}</ul>` +
        '<div class="flowline"><button class="btn ghost" type="button" data-demo="back">Back</button><button class="btn" type="button" data-demo="again">Start again</button></div>';
    }
    const s = STEPS[state.step], picked = state.answers[state.step];
    return `${label}<p class="muted">Step ${state.step + 1} of ${STEPS.length}</p><h2 tabindex="-1" style="border:0;margin-top:0">${e(s.title)}</h2><p>${e(s.text)}</p>` +
      `<div class="flowline" role="img" aria-label="Money in this step: ${e(s.flow.join(', then '))}">${s.flow.map(x => / ETH$/.test(x) ? `<b aria-hidden="true">${e(x)} →</b>` : `<span aria-hidden="true">${e(x)}</span>`).join('')}</div>` +
      `<div class="choices" role="group" aria-label="Your choice">${s.choices.map((c, i) => `<button class="btn ghost" type="button" data-demo="answer" data-value="${i}" aria-pressed="${picked === i}">${e(c.text)}</button>`).join('')}</div>` +
      (picked === null ? '' : `<p class="said" role="status"><b>${s.choices[picked].good ? 'Good choice.' : 'Think again.'}</b> ${e(s.choices[picked].say)}</p>`) +
      `<div class="flowline"><button class="btn ghost" type="button" data-demo="back"${state.step ? '' : ' disabled'}>Back</button><button class="btn" type="button" data-demo="next"${picked === null ? ' disabled' : ''}>Next</button></div>`;
  }
  globalThis.demoCase = {STEPS, start, act, html};
  const box = document.getElementById('demo');
  if (!box) return;
  let state = start();
  box.innerHTML = html(state);
  box.addEventListener('click', ev => {
    const b = ev.target.closest('[data-demo]');
    if (!b || b.disabled) return;
    const step = state.step, value = b.dataset.value;
    state = act(state, b.dataset.demo, value === undefined ? undefined : Number(value));
    box.innerHTML = html(state);
    // the page was redrawn: focus stays with the person instead of falling back to the top
    (state.step !== step || b.dataset.demo === 'again' ? box.querySelector('h2') : box.querySelector(`[data-value="${value}"]`))?.focus();
  });
})();

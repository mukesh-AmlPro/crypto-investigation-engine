'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {checkAlertCase} = require('../../backend/scripts/browser_monitor_case_check.cjs');

function fixture(deniedStatus = 404) {
  const events = [];
  const browser = {
    async newPage(options) {
      events.push(options);
      let respond;
      return {
        goto(url) { assert.equal(new URL(url).hash, '#watchlist'); },
        url: () => 'http://localhost/dashboard/#cases',
        waitForResponse(matches) {
          return new Promise(resolve => {
            respond = id => {
              const result = {
                request: () => ({method: () => 'GET'}),
                url: () => 'http://localhost/api/v1/cases/' + id,
                status: () => id.endsWith('-allowed') ? 200 : (options?.hasTouch ? deniedStatus : 404)
              };
              assert.ok(matches(result));
              resolve(result);
            };
          });
        },
        locator(selector) {
          function activate(method) {
            const id = selector.match(/^\[data-open-alert-case="([^"]+)"\]$/)[1];
            events.push(method + ' ' + id);
            respond(id);
          }
          return {
            fill() {},
            click() { if (selector !== '#loginButton') activate('click'); },
            tap() { activate('tap'); },
            getByText(text, options) {
              assert.equal(selector, '#caseDetail:not(.hidden)');
              assert.equal(text, 'Browser fixture case allowed');
              assert.ok(options.exact);
              return {waitFor() { events.push('visible'); }};
            },
            waitFor(options) {
              if (selector === '#caseDetail') events.push(options.state);
            }
          };
        }
      };
    },
    close() { events.push('closed'); }
  };
  return {events, chromium: {launch: () => browser}};
}

test('desktop and touch tablet both open the allowed case and hide denied details', async () => {
  const {events, chromium} = fixture();
  await checkAlertCase(chromium);
  assert.deepEqual(events, [
    undefined, 'click browser-monitor-allowed', 'visible', 'click browser-monitor-denied', 'hidden',
    {viewport: {width: 768, height: 1024}, hasTouch: true},
    'tap browser-monitor-allowed', 'visible', 'tap browser-monitor-denied', 'hidden', 'closed'
  ]);
});

test('unexpected access on tablet fails the check and closes the browser', async () => {
  const tablet = fixture(200);
  await assert.rejects(checkAlertCase(tablet.chromium), {actual: 200, expected: 404});
  assert.equal(tablet.events.at(-1), 'closed');
});

// Where the links in a roadmap's Markdown lead (src/links.js), for text read from the snapshot's mirror of the roadmap
// repository and for text read from the repository since (a roadmap added or rewritten after the snapshot):
//   node --test atlas/tests/links.test.mjs
import {test} from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {dirname, join} from 'node:path';
import {fileURLToPath} from 'node:url';
import vm from 'node:vm';

// The page's code is beside the tests (../src), here and in the data repository's copy of the Atlas.
const SOURCE = join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'links.js');
const sandbox = {window: {}, URL};
vm.runInNewContext(readFileSync(SOURCE, 'utf8'), sandbox, {filename: 'links.js'});
const TauLinks = sandbox.window.TauLinks;

const PAGE = 'https://taucetiproject.org/atlas/tauceti/';
const BLOB = 'https://github.com/TauCetiProject/TauCetiRoadmap/blob/main/';
const roadmap = (folder, sourcePath, more = {}) => ({id: 'tauceti:' + folder, origin: 'tauceti', sourcePath, readmeSource: BLOB + folder + '/README.md', ...more});
// As the Tau Ceti page has them: a roadmap of the snapshot (read from its mirror), one rewritten since (its current
// README, in the repository), one rewritten since that has also moved to Completed/ (its id is still the snapshot's),
// one of the snapshot that has moved but was not rewritten, two added after the snapshot, and one of the campaign.
const DATA = {
  roadmaps: [
    roadmap('TauCetiRoadmap/Curves', 'content/tau-ceti/Curves/README.md', {repositoryPath: 'TauCetiRoadmap/Curves/README.md', statusMarkdown: '# Status'}),
    roadmap('TauCetiRoadmap/HeegaardFloer', 'TauCetiRoadmap/HeegaardFloer/README.md', {repositoryPath: 'TauCetiRoadmap/HeegaardFloer/README.md'}),
    roadmap('TauCetiRoadmap/ConformalMapping', 'Completed/ConformalMapping/README.md', {readmeSource: BLOB + 'Completed/ConformalMapping/README.md'}),
    roadmap('TauCetiRoadmap/Covers', 'content/tau-ceti/Covers/README.md', {readmeSource: BLOB + 'Completed/Covers/README.md'}),
    roadmap('TauCetiRoadmap/MorseTheory', 'TauCetiRoadmap/MorseTheory/README.md'),
    roadmap('TauCetiRoadmap/RepresentationTheory/SchurWeyl', 'TauCetiRoadmap/RepresentationTheory/SchurWeyl/README.md'),
    {id: 'ArithmeticKTheory', origin: 'campaign', sourcePath: 'content/campaign/ArithmeticKTheory/README.md'},
    {id: 'tauceti:TauCetiRoadmap/Proposed', origin: 'proposed', sourcePath: 'https://github.com/someone/TauCetiRoadmap/blob/branch/TauCetiRoadmap/Proposed/README.md'},
  ],
  documents: [{id: 'guide', sourcePath: 'content/campaign-guide/CONVENTIONS.md'}],
};
const links = TauLinks.create(DATA);
const lead = (raw, base) => { const to = links.resolve(raw, base, PAGE); return to && (to.roadmap ? [to.roadmap.id.split('/').pop(), to.kind, to.hash] : to.document ? [to.document.id, to.hash] : to.href); };
const CURRENT = 'TauCetiRoadmap/HeegaardFloer/README.md', SNAPSHOT = 'content/tau-ceti/Curves/README.md';

test('a README read from the repository names the roadmaps beside it, whenever they joined the atlas', () => {
  // The finding: a roadmap rewritten since the snapshot links to one added after it.
  assert.deepEqual(lead('../MorseTheory/README.md', CURRENT), ['MorseTheory', 'readme', '']);
  assert.deepEqual(lead('../MorseTheory/README.md#layer-1-morse-functions', CURRENT), ['MorseTheory', 'readme', '#layer-1-morse-functions']);
  assert.deepEqual(lead('../RepresentationTheory/SchurWeyl/README.md', CURRENT), ['SchurWeyl', 'readme', '']);
  // One of the snapshot, which the atlas still has under its mirror path.
  assert.deepEqual(lead('../Curves/README.md', CURRENT), ['Curves', 'readme', '']);
  // A roadmap's folder is the roadmap.
  assert.deepEqual(lead('../MorseTheory/', CURRENT), ['MorseTheory', 'readme', '']);
  assert.deepEqual(lead('../Curves', CURRENT), ['Curves', 'readme', '']);
  assert.deepEqual(lead('../Curves/STATUS.md', CURRENT), ['Curves', 'status', '']);
  assert.deepEqual(lead('../MorseTheory/PROGRESS.md', CURRENT), ['MorseTheory', 'progress', '']);
});

test('a roadmap that has moved to Completed/ is found under its old folder and under its new one', () => {
  assert.deepEqual(lead('../ConformalMapping/README.md', CURRENT), ['ConformalMapping', 'readme', '']);
  assert.deepEqual(lead('../../Completed/ConformalMapping/README.md', CURRENT), ['ConformalMapping', 'readme', '']);
  assert.deepEqual(lead('../Covers/README.md', CURRENT), ['Covers', 'readme', '']);
  assert.deepEqual(lead('../../Completed/Covers/README.md#layer-0', CURRENT), ['Covers', 'readme', '#layer-0']);
  // Its own current README is resolved where it is now, under Completed/.
  const moved = 'Completed/ConformalMapping/README.md';
  assert.deepEqual(lead('../../TauCetiRoadmap/MorseTheory/README.md', moved), ['MorseTheory', 'readme', '']);
  assert.deepEqual(lead('../Covers/README.md', moved), ['Covers', 'readme', '']);
  assert.equal(lead('notes/plan.md', moved), BLOB + 'Completed/ConformalMapping/notes/plan.md');
});

test('a file that is no roadmap of the atlas opens on GitHub, where the README is now', () => {
  assert.equal(lead('notes/plan.md#step-2', CURRENT), BLOB + 'TauCetiRoadmap/HeegaardFloer/notes/plan.md#step-2');
  assert.equal(lead('../Unknown/README.md', CURRENT), BLOB + 'TauCetiRoadmap/Unknown/README.md');
  assert.equal(lead('../../docs/a%20b.md', CURRENT), BLOB + 'docs/a%20b.md');
  assert.equal(links.resolve('notes/plan.md', CURRENT, PAGE).repository, true);
  // Never an address beside the page, which has no such file.
  for (const raw of ['notes/plan.md', '../Unknown/README.md', '../../docs/', 'x.lean'])
    assert.ok(lead(raw, CURRENT).startsWith(BLOB), raw);
  // From the root is from the repository's root, as GitHub reads it.
  assert.equal(lead('/TauCetiRoadmap/Unknown/README.md', CURRENT), BLOB + 'TauCetiRoadmap/Unknown/README.md');
  assert.deepEqual(lead('/TauCetiRoadmap/MorseTheory/README.md', CURRENT), ['MorseTheory', 'readme', '']);
});

test('the snapshot\'s text names a roadmap by its mirror path, also one rewritten or added since', () => {
  assert.deepEqual(lead('../Covers/README.md', SNAPSHOT), ['Covers', 'readme', '']);
  assert.deepEqual(lead('../Covers/STATUS.md#frontier', SNAPSHOT), ['Covers', 'status', '#frontier']);
  // Rewritten since: its sourcePath is no longer the mirror's.
  assert.deepEqual(lead('../HeegaardFloer/README.md', SNAPSHOT), ['HeegaardFloer', 'readme', '']);
  assert.deepEqual(lead('../ConformalMapping/README.md', SNAPSHOT), ['ConformalMapping', 'readme', '']);
  assert.deepEqual(lead('../Completed/ConformalMapping/README.md', SNAPSHOT), ['ConformalMapping', 'readme', '']);
  // Added since, and named by a text still read from the mirror (a rewritten roadmap whose base stayed the snapshot's).
  assert.deepEqual(lead('../MorseTheory/README.md', 'content/tau-ceti/HeegaardFloer/README.md'), ['MorseTheory', 'readme', '']);
  // A file of the snapshot keeps the address it had, beside the page.
  assert.equal(lead('notes/plan.md', SNAPSHOT), PAGE + 'content/tau-ceti/Curves/notes/plan.md');
  assert.equal(links.resolve('notes/plan.md', SNAPSHOT, PAGE).repository, false);
});

test('other text is resolved as it is written', () => {
  assert.deepEqual(lead('../ArithmeticKTheory/README.md', 'content/campaign/Other/README.md'), ['ArithmeticKTheory', 'readme', '']);
  assert.deepEqual(lead('../campaign-guide/CONVENTIONS.md#names', 'content/campaign/README.md'), ['guide', '#names']);
  assert.equal(lead('../Missing/README.md', 'content/campaign/Other/README.md'), PAGE + 'content/campaign/Missing/README.md');
  // A proposed roadmap's README is read at its branch's address, and is no folder of the repository's main branch.
  const branch = 'https://github.com/someone/TauCetiRoadmap/blob/branch/TauCetiRoadmap/Proposed/README.md';
  assert.equal(lead('notes.md', branch), 'https://github.com/someone/TauCetiRoadmap/blob/branch/TauCetiRoadmap/Proposed/notes.md');
  assert.deepEqual(lead('README.md', branch), ['Proposed', 'readme', '']);
  assert.equal(lead('../Proposed/README.md', CURRENT), BLOB + 'TauCetiRoadmap/Proposed/README.md');
  assert.equal(lead('https://example.org/x', CURRENT), 'https://example.org/x');
  assert.equal(links.resolve('https://example.org/x', CURRENT, PAGE).repository, false);
  assert.equal(lead('mailto:someone@example.org', CURRENT), 'mailto:someone@example.org');
  assert.equal(links.resolve('http://[', CURRENT, PAGE), null);
});

test('a path is an address as the page resolves it', () => {
  assert.equal(TauLinks.fileURL('', PAGE), '#');
  assert.equal(TauLinks.fileURL('content/a.md', PAGE), PAGE + 'content/a.md');
  assert.equal(TauLinks.fileURL('/srv/a.md', PAGE), 'file:///srv/a.md');
  assert.equal(TauLinks.fileURL('https://example.org/a.md', PAGE), 'https://example.org/a.md');
  assert.equal(TauLinks.fileURL('content/a.md', 'file:///home/x/index.html'), 'file:///home/x/content/a.md');
  // A document's own file: on GitHub when it was read from the repository as it is now, else beside the page.
  assert.equal(TauLinks.sourceURL('TauCetiRoadmap/HeegaardFloer/README.md', PAGE), BLOB + 'TauCetiRoadmap/HeegaardFloer/README.md');
  assert.equal(TauLinks.sourceURL('Completed/ConformalMapping/STATUS.md', PAGE), BLOB + 'Completed/ConformalMapping/STATUS.md');
  assert.equal(TauLinks.sourceURL('content/tau-ceti/Curves/README.md', PAGE), PAGE + 'content/tau-ceti/Curves/README.md');
  assert.equal(TauLinks.sourceURL('content/campaign-guide/CONVENTIONS.md', PAGE), PAGE + 'content/campaign-guide/CONVENTIONS.md');
  assert.equal(TauLinks.sourceURL('', PAGE), '#');
});

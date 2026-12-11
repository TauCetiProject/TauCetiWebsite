/* Where a link written in the atlas's Markdown leads: a roadmap of the atlas, a document it carries, or a file. */
(function () {
  'use strict';

  // The text the atlas shows was read from one of three places, and a relative link in it is written against the
  // place it was read from (the Markdown's base path, a layer's or a roadmap's sourcePath):
  // - the snapshot's mirror of the roadmap repository: content/tau-ceti/<Name>/README.md, which there is
  //   TauCetiRoadmap/<Name>/README.md, and content/tau-ceti/Completed/<Name>/README.md, which is Completed/<Name>/README.md;
  // - the roadmap repository itself, for a roadmap added or rewritten since the snapshot (scripts/tauceti_progress.py):
  //   the README's path there now, TauCetiRoadmap/<Name>/README.md or Completed/<Name>/README.md;
  // - anything else (the campaign's documents, a proposed roadmap's README at its branch's address), which is
  //   resolved as it is written.
  // The same roadmap is therefore named by different paths in different texts: by its mirror path in the snapshot's,
  // by its folder in the repository in a current README's, and by its old folder in a README written before it moved
  // to Completed/. A link is matched against all of them.
  const REPOSITORY = 'https://github.com/TauCetiProject/TauCetiRoadmap/blob/main/';
  const MIRROR = 'content/tau-ceti/';
  const ROOT = 'https://repository.invalid/';   // stands for the repository's root while a relative link is resolved
  const README = /README\.md$/;
  const REPORTS = [['readme', 'README.md'], ['status', 'STATUS.md'], ['progress', 'PROGRESS.md']];

  // A path as the page's address resolves it; '#' when there is none. `page` is the page's own address.
  function fileURL(path, page) {
    if (!path) return '#';
    try {
      if (/^(https?:|file:)/.test(path)) return new URL(path).href;
      if (path.startsWith('/')) return new URL(path, 'file:///').href;
      return new URL(path, page).href;
    } catch (error) {
      return '#';
    }
  }

  // The path in the roadmap repository that a base path of the atlas names, or null when it names none (an address is
  // resolved as it is written); `mirrored` says that it is the snapshot's copy of that file, not the file as the
  // repository has it now.
  function inRepository(path) {
    const text = String(path || '');
    if (text.startsWith(MIRROR + 'Completed/')) return { path: text.slice(MIRROR.length), mirrored: true };
    if (text.startsWith(MIRROR)) return { path: 'TauCetiRoadmap/' + text.slice(MIRROR.length), mirrored: true };
    if (/^(TauCetiRoadmap|Completed)\//.test(text)) return { path: text, mirrored: false };
    return null;
  }

  // Where a document's own file is read: on GitHub when the atlas read it from the roadmap repository as it is now (the
  // page has no copy of it), else its address as the page resolves it.
  function sourceURL(path, page) {
    const found = inRepository(path);
    return found && !found.mirrored ? REPOSITORY + found.path.split('/').map(encodeURIComponent).join('/') : fileURL(path, page);
  }

  // The path in the roadmap repository of a README cited on GitHub, at whichever commit; else null.
  function cited(address) {
    const found = /^https:\/\/github\.com\/TauCetiProject\/TauCetiRoadmap\/blob\/[^/]+\/([^?#]+)/.exec(String(address || ''));
    return found ? { path: decodeURIComponent(found[1]) } : null;
  }

  // The snapshot's mirror of a path of the roadmap repository.
  function mirror(path) {
    return MIRROR + (path.startsWith('Completed/') ? path : path.replace(/^TauCetiRoadmap\//, ''));
  }

  function create(data) {
    const roadmaps = data.roadmaps || [], documents = data.documents || [];

    // Every README path in the roadmap repository that names this roadmap: where its text was read from, where the
    // snapshot had it, where its id's folder puts it, and where its README is cited on GitHub.
    function repositoryPaths(roadmap) {
      if (roadmap.origin !== 'tauceti') return [];
      const paths = [inRepository(roadmap.sourcePath), inRepository(roadmap.repositoryPath), cited(roadmap.readmeSource)].filter(Boolean).map(found => found.path);
      if (String(roadmap.id).startsWith('tauceti:')) paths.push(roadmap.id.slice('tauceti:'.length) + '/README.md');
      return [...new Set(paths.filter(path => README.test(path)))];
    }
    const known = roadmaps.map(roadmap => ({ roadmap, paths: repositoryPaths(roadmap) }));

    // Where the link `raw`, written in Markdown whose base path is `base`, leads, on the page at `page`:
    //   {roadmap, kind, hash}  a roadmap of the atlas: its README ('readme') or its status or progress report;
    //   {document, hash}       a document the atlas carries;
    //   {href, repository}     anything else: its address. `repository` is true when the Markdown was read from the
    //                          roadmap repository as it is now and the link is to a file there, whose address is then
    //                          the file's on GitHub (a link from the root, /docs/x.md, is from the repository's root);
    //   null                   when the link cannot be read.
    function resolve(raw, base, page) {
      let url;
      try { url = new URL(raw, fileURL(base, page)); } catch (error) { return null; }
      const target = url.href.split('#')[0], hash = url.hash;
      const at = path => fileURL(path, page) === target;
      // As written: text read from the same place as the roadmap or the document it names.
      for (const { roadmap } of known) {
        for (const [kind, name] of REPORTS) {
          if (roadmap.sourcePath && at(roadmap.sourcePath.replace(README, name))) return { roadmap, kind, hash };
        }
      }
      // A roadmap rewritten or moved since the snapshot is not where the snapshot's text says: that text names it by
      // its path in the mirror.
      for (const { roadmap, paths } of known) {
        for (const [kind, name] of REPORTS) {
          if (paths.some(path => at(mirror(path).replace(README, name)))) return { roadmap, kind, hash };
        }
      }
      const document = documents.find(item => at(item.sourcePath));
      if (document) return { document, hash };
      // In the roadmap repository: the link is resolved where its text is there, and names a roadmap by any of its paths.
      const from = inRepository(base);
      if (!from) return { href: url.href, repository: false };
      let inside;
      try { inside = new URL(raw, ROOT + from.path); } catch (error) { return null; }
      // An address of its own is no path of the repository.
      if (!inside.href.startsWith(ROOT)) return { href: url.href, repository: false };
      const path = decodeURIComponent(inside.pathname.slice(1));
      const folder = path.replace(/\/$/, '');
      for (const { roadmap, paths } of known) {
        for (const [kind, name] of REPORTS) {
          if (paths.some(readme => readme.replace(README, name) === path)) return { roadmap, kind, hash };
        }
        // A link to a roadmap's folder is a link to the roadmap.
        if (paths.some(readme => readme.replace(/\/README\.md$/, '') === folder)) return { roadmap, kind: 'readme', hash };
      }
      // A file that is no roadmap of the atlas. Text read from the repository as it is now links to the file there; the
      // snapshot's copy of a text keeps the address it always had, beside the page.
      return from.mirrored ? { href: url.href, repository: false } : { href: REPOSITORY + inside.pathname.slice(1) + hash, repository: true };
    }

    return Object.freeze({ resolve });
  }

  window.TauLinks = Object.freeze({ create, fileURL, sourceURL });
})();

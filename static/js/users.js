document.addEventListener("DOMContentLoaded", function () {
  "use strict";
  var TC = window.TC;

  function table(head, rows) {
    return TC.el("div", { class: "table-wrap" }, [TC.el("table", { class: "data" }, [
      TC.el("thead", null, [TC.el("tr", null, head.map(function (h) { return TC.el("th", { class: h[1] || null, text: h[0] }); }))]),
      TC.el("tbody", null, rows),
    ])]);
  }

  TC.local("dependents.json").then(function (d) {
    var n = d.dates.length - 1;
    TC.set("repos", TC.fmt(d.dependency[n] + d.vendored[n]), "as of " + TC.dayYear(d.updated));
    TC.set("dependency", TC.fmt(d.dependency[n]));
    TC.set("vendored", TC.fmt(d.vendored[n]));
    TC.set("palomar", TC.fmt(d.palomar[n]));
    TC.$("#repos").replaceChildren(table([["Repository"], ["Uses Tau Ceti as"], ["Since"], ["Stars", "n"]], d.repos.map(function (r) {
      return TC.el("tr", null, [
        TC.el("td", null, [
          TC.el("a", { href: TC.GH + r.name, text: r.name }),
          r.archived ? TC.el("span", { class: "muted small", text: " (archived)" }) : null,
          r.description ? TC.el("div", { class: "muted small", text: r.description }) : null,
        ]),
        TC.el("td", { style: "white-space:nowrap", text: r.kind === "dependency" ? "git dependency" : "vendored copy" }),
        TC.el("td", { style: "white-space:nowrap", text: TC.dayYear(r.added) }),
        TC.el("td", { class: "n", text: TC.fmt(r.stars) }),
      ]);
    })));
    TC.$("#registrations").replaceChildren(table([["Entry"], ["Authors"], ["Registered"]], d.registrations.map(function (e) {
      return TC.el("tr", null, [
        TC.el("td", null, [TC.el("a", { href: "https://palomar-registry.org/entry.html?id=" + encodeURIComponent(e.id), text: e.title })]),
        TC.el("td", { text: e.authors.join(", ") }),
        TC.el("td", { style: "white-space:nowrap", text: e.registered ? TC.dayYear(e.registered) : "—" }),
      ]);
    })));
  }).catch(function (e) { TC.fail("#repos", e); TC.fail("#registrations", e); });
});

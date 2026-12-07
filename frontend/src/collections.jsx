import React from "react";

export function Vocabulary({ labels }) {
  return labels.map((label) => (
    <span key={label} className="gloss">
      {label}
    </span>
  ));
}
export function DailyWords({ words, labels, add }) {
  return words.map((word) => {
    const trained = labels.includes(word);
    return (
      <button
        key={word}
        type="button"
        className="gloss daily-word"
        title={
          trained
            ? "Trained live camera label; click to add it manually"
            : "Manual sentence word; not trained for live camera recognition"
        }
        data-trained={String(trained)}
        onClick={() => add(word)}
      >
        {word}
      </button>
    );
  });
}
export function Tokens({ labels }) {
  return labels.map((word, i) => (
    <span key={i} className="token">
      {word}
    </span>
  ));
}
export function HistoryRows({ rows }) {
  return rows.map((row, i) => (
    <div key={i} className="history-row">
      <strong>{row.sentence}</strong>
      <span>{row.labels.join("  ·  ") + "   /   " + row.at}</span>
    </div>
  ));
}
export function VoiceOptions({ voices, empty }) {
  return voices.length ? (
    voices.map((v) => (
      <option key={v.name} value={v.name}>
        {v.language ? `${v.name} · ${v.language}` : v.name}
      </option>
    ))
  ) : (
    <option value="">{empty}</option>
  );
}
export function LiveTrials({ labels, tests, evaluation, active, start }) {
  return labels.map((label) => {
    const result = tests[label],
      trials = result.trials || [],
      offline = evaluation?.test_per_label?.[label];
    return (
      <article className="test-item" key={label}>
        <h3>{label}</h3>
        <p>
          {"Expected label: " +
            label +
            (offline
              ? ` · isolated held-out set: ${offline.correct}/${offline.clips}`
              : "")}
        </p>
        <div className="test-result" id={"result-" + label}>
          {trials.length
            ? trials
                .map(
                  (t, i) =>
                    `#${i + 1} expected ${t.expected} → ${t.actual} · ${t.expected === t.actual ? "PASS" : "FAIL"} · raw gap ${Number(t.margin || 0).toFixed(3)} · ${t.at}`,
                )
                .join("\n")
            : result.status}
        </div>
        <button
          className="btn ghost"
          disabled={active !== null}
          onClick={() => start(label)}
        >
          {trials.length ? "Repeat live trial" : "Start live trial"}
        </button>
      </article>
    );
  });
}
export function RuleResults({ rows }) {
  return rows.map((r, i) => (
    <div key={i} className="history-row">
      <strong>
        {(r.passed ? "PASS" : "FAIL") + " · " + r.labels.join(" + ")}
      </strong>
      <span>
        {"Expected: " +
          r.expected +
          "  |  Actual: " +
          (r.actual || "unsupported")}
      </span>
    </div>
  ));
}
export function SignClips({ labels, assets }) {
  return labels.map((label, i) => {
    const asset = assets.signs?.[label];
    return asset?.verified && asset.file ? (
      <video
        key={i}
        src={"/assets/signs/" + asset.file}
        controls
        loop
        muted
        playsInline
        style={{
          maxWidth: "100%",
          maxHeight: "230px",
          borderRadius: "10px",
          margin: "6px",
        }}
      />
    ) : (
      <div key={i} className="history-row">
        {label + " · verified ISL sign clip missing"}
      </div>
    );
  });
}
export function WordNotice({ text }) {
  return <div className="history-row">{text}</div>;
}

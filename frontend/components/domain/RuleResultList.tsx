import type { RuleResult } from "../../lib/api";
import { isRulePassing, ruleLabel, summarizeRules } from "../../lib/domain";
import { formatPercent } from "../../lib/format";
import { Icon } from "../ui/Icon";

function RuleDetail({ rule }: { rule: RuleResult }) {
  const passing = isRulePassing(rule);
  return (
    <li className={`rule-item ${passing ? "pass" : "hold"}`}>
      <span className="rule-item-icon" aria-hidden="true">
        <Icon name={passing ? "check" : "alert"} size={13} strokeWidth={2.4} />
      </span>
      <div>
        <div className="rule-item-title">
          {ruleLabel(rule)}
          <span className="visually-hidden">{passing ? " passed" : " needs review"}</span>
        </div>
        <p>{rule.reason}</p>
        {rule.matches && rule.matches.length > 0 && (
          <div className="rule-candidates" aria-label="HSN candidates">
            {rule.matches.slice(0, 3).map((match) => (
              <span key={match.code} className="chip">
                <b>{match.code}</b> {match.description.split(" ").slice(0, 4).join(" ")} · {match.score.toFixed(2)}
              </span>
            ))}
          </div>
        )}
        {rule.candidates && rule.candidates.length > 0 && (
          <div className="rule-candidates" aria-label="Vendor candidates">
            {rule.candidates.slice(0, 3).map((candidate) => (
              <span key={candidate.name} className="chip">
                {candidate.name} · {formatPercent(candidate.score)}
              </span>
            ))}
          </div>
        )}
      </div>
    </li>
  );
}

/** Rule results grouped into the six checks reviewers care about. */
export function RuleResultList({ rules, compact = false }: { rules: RuleResult[] | null | undefined; compact?: boolean }) {
  const groups = summarizeRules(rules);
  if (compact) {
    return (
      <ul className="rule-summary" aria-label="Validation summary">
        {groups.map((group) => (
          <li key={group.key} className={`rule-pill ${group.state}`} title={group.description}>
            <Icon name={group.state === "pass" ? "check" : group.state === "hold" ? "alert" : "info"} size={12} strokeWidth={2.4} />
            {group.label}
            <span className="visually-hidden">
              {group.state === "pass" ? " passed" : group.state === "hold" ? " needs review" : " not run"}
            </span>
          </li>
        ))}
      </ul>
    );
  }
  return (
    <div className="rule-groups">
      {groups.map((group) => (
        <section key={group.key} className={`rule-group ${group.state}`} aria-label={group.label}>
          <header>
            <span className={`rule-group-state ${group.state}`}>
              <Icon name={group.state === "pass" ? "checkCircle" : group.state === "hold" ? "alert" : "info"} size={15} />
            </span>
            <div>
              <h4>{group.label}</h4>
              <p>{group.state === "not_run" ? "Not run for this invoice" : group.description}</p>
            </div>
            <span className={`rule-group-label ${group.state}`}>
              {group.state === "pass" ? "Passed" : group.state === "hold" ? "Needs review" : "Not run"}
            </span>
          </header>
          {group.rules.length > 0 && (
            <ul className="rule-items">
              {group.rules.map((rule, index) => (
                <RuleDetail key={`${rule.rule_name ?? "vendor"}-${index}`} rule={rule} />
              ))}
            </ul>
          )}
        </section>
      ))}
    </div>
  );
}

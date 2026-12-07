import { View } from "../view.jsx";
import AgePanel from "./AgePanel.jsx";
import SpeakerPanel from "./SpeakerPanel.jsx";

export default function TestPage() {
  return (
    <View as="section" className={"page-panel"} id={"testPage"}>
      <div className={"layout"}>
        <AgePanel />
        <SpeakerPanel />
        <section className={"card wide-card"}>
          <div className={"card-head"}>
            <div>
              <View as="h2" id={"liveTestTitle"}>
                {"Live camera tests · loading model labels"}
              </View>
              <p className={"sub"}>
                {
                  "Start a test, perform one sign, and let the live model produce a stable prediction. Manual input never counts here."
                }
              </p>
            </div>
            <View as="span" className={"session-tag"} id={"testSummary"}>
              {"Not tested"}
            </View>
          </div>
          <View as="div" className={"test-grid"} id={"wordTests"}></View>
          <p className={"notice"}>
            <strong>{"Scoring:"}</strong>
            {
              " pass requires an actual live stabilized model label equal to the expected label. The model does not output calibrated probabilities; the UI shows an uncalibrated decision-score margin instead of presenting it as confidence."
            }
          </p>
        </section>
        <section className={"card wide-card"}>
          <div className={"card-head"}>
            <div>
              <h2>{"Sentence rule checks"}</h2>
              <p className={"sub"}>
                {
                  "These checks exercise the existing sentence composer and are separate from camera tests."
                }
              </p>
            </div>
            <View
              as="button"
              className={"btn secondary"}
              id={"runSentenceTests"}
            >
              {"Run sentence checks"}
            </View>
          </div>
          <View
            as="div"
            className={"history-list"}
            id={"sentenceTestResults"}
          ></View>
          <div className={"divider"}></div>
          <div className={"label"}>
            {"Manual sentence test · never counted as live recognition"}
          </div>
          <div className={"hardware-row"}>
            <View
              as="input"
              id={"manualLabels"}
              placeholder={"Example: I TOMORROW SCHOOL GO"}
            />
            <View as="button" className={"btn ghost"} id={"manualCompose"}>
              {"Preview"}
            </View>
          </div>
          <View as="div" id={"manualResult"} className={"test-result"}>
            {"Type supported gloss labels to check an existing rule."}
          </View>
        </section>
      </div>
    </View>
  );
}

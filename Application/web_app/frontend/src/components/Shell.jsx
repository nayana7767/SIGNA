import Footer from "./Footer.jsx";
import Header from "./Header.jsx";
import Hero from "./Hero.jsx";
import Navigation from "./Navigation.jsx";
import ProgressSteps from "./ProgressSteps.jsx";
import SignPage from "./SignPage.jsx";
import SpeechPage from "./SpeechPage.jsx";
import SystemStatus from "./SystemStatus.jsx";
import TestPage from "./TestPage.jsx";

export default function Shell() {
  return (
    <main className={"shell"}>
      <Header />
      <Hero />
      <SystemStatus />
      <ProgressSteps />
      <Navigation />
      <SignPage />
      <SpeechPage />
      <TestPage />
      <Footer />
    </main>
  );
}

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { Footer } from "@/components/Footer";
import { ProfileHealthBanner } from "@/components/ProfileHealthBanner";
import { Sidebar } from "@/components/Sidebar";
import { Automation } from "@/pages/automation";
import { JobGrid } from "@/pages/eligible-jobs";
import { JobTracker } from "@/pages/job-tracker";
import { Resumes } from "@/pages/resumes";
import { QuestionAnswering } from "@/pages/question-answering";
import { EmailGenerator } from "@/pages/email-generator";
import { Analytics } from "@/pages/analytics";
import { ProfileManagement } from "@/pages/profile";
import { Settings } from "@/pages/settings";

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      refetchOnWindowFocus: false,
    },
  },
});

function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <div className="h-screen bg-background text-foreground font-sans selection:bg-indigo-500 selection:text-white flex flex-col md:flex-row overflow-hidden">
          <Sidebar />

          <div className="flex-1 flex flex-col min-w-0 relative h-auto md:h-full overflow-hidden md:overflow-visible">
            <div className="absolute top-0 left-1/4 w-96 h-96 bg-indigo-500/10 rounded-full blur-3xl pointer-events-none -z-10" />
            <div className="absolute bottom-0 right-1/4 w-96 h-96 bg-purple-500/10 rounded-full blur-3xl pointer-events-none -z-10" />

            <main className="flex-1 overflow-y-auto">
              <div className="min-h-full flex flex-col">
                <div className="flex-1">
                  <ProfileHealthBanner />
                  <Routes>
                    <Route path="/" element={<Automation />} />
                    <Route path="/eligible" element={<JobGrid />} />
                    <Route path="/jobs" element={<JobTracker />} />
                    <Route path="/resumes" element={<Resumes />} />
                    <Route path="/application-qa" element={<QuestionAnswering />} />
                    <Route path="/outreach-emails" element={<EmailGenerator />} />
                    <Route path="/analytics" element={<Analytics />} />
                    <Route path="/profile" element={<ProfileManagement />} />
                    <Route path="/settings" element={<Settings />} />

                    {/* Legacy route redirects */}
                    <Route path="/resume-creation" element={<Navigate to="/resumes" replace />} />
                    <Route path="/question-answering" element={<Navigate to="/application-qa" replace />} />
                    <Route path="/email-generator" element={<Navigate to="/outreach-emails" replace />} />
                  </Routes>
                </div>
                <Footer />
              </div>
            </main>
          </div>
        </div>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;

import React, { Suspense, lazy } from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import "./index.css";
import { SessionProvider, useSession } from "./session";
import Shell, { homeFor } from "./components/Shell";
import { AcceptInvite, ForgotPassword, Login, ParentReply } from "./pages/Auth";
import AgencyLogin from "./pages/AgencyLogin";
import Settings from "./pages/owner/Settings";
import Profile from "./pages/Profile";
import AuditLog from "./pages/AuditLog";
import Notices from "./pages/Notices";
import ConsoleLogin from "./pages/console/ConsoleLogin";
import ConsoleHome from "./pages/console/ConsoleHome";
import Subscribers from "./pages/console/Subscribers";
import SchoolDetail from "./pages/console/SchoolDetail";
import Plans from "./pages/console/Plans";
import Invoices from "./pages/console/Invoices";
import ConsoleSettings from "./pages/console/ConsoleSettings";
// Charts (ECharts) load only when the dashboard opens.
const OwnerHome = lazy(() => import("./pages/owner/OwnerHome"));
import Admins from "./pages/owner/Admins";
import Campuses from "./pages/owner/Campuses";
import Billing from "./pages/owner/Billing";
import AdminHome from "./pages/admin/AdminHome";
import Students from "./pages/admin/Students";
import Teachers from "./pages/admin/Teachers";
import Classes from "./pages/admin/Classes";
import AttendanceAdmin from "./pages/admin/AttendanceAdmin";
import Fees from "./pages/admin/Fees";
import Messages from "./pages/admin/Messages";
import Timetable from "./pages/admin/Timetable";
import Cover from "./pages/admin/Cover";
import Holidays from "./pages/admin/Holidays";
import LeaveMessages from "./pages/LeaveMessages";
// Exam papers pull in the Word (.docx) generator: load them only when opened.
const Papers = lazy(() => import("./pages/teacher/Papers"));
const PaperEditor = lazy(() => import("./pages/teacher/Papers").then((m) => ({ default: m.PaperEditor })));
const PaperDesk = lazy(() => import("./pages/admin/PaperDesk"));
const Explore = lazy(() => import("./pages/Explore"));
const ExploreSection = lazy(() => import("./pages/Explore").then((m) => ({ default: m.SectionPage })));
const ExploreTeacher = lazy(() => import("./pages/Explore").then((m) => ({ default: m.TeacherPage })));
const PaperDeskDetail = lazy(() => import("./pages/admin/PaperDesk").then((m) => ({ default: m.PaperDeskDetail })));
const Lazy = ({ children }) => <Suspense fallback={<div className="p-6 text-sm text-slate-500">Loading…</div>}>{children}</Suspense>;
import TeacherHome from "./pages/teacher/TeacherHome";
import Register from "./pages/teacher/Register";
import History from "./pages/teacher/History";
import Corrections from "./pages/teacher/Corrections";
import Family from "./pages/family/Family";

function Guard({ mode, roles, children }) {
  const { session } = useSession();
  if (!session) return <Navigate to={mode === "console" ? "/console/login" : "/login"} replace />;
  if (mode && session.mode !== mode) return <Navigate to={homeFor(session)} replace />;
  if (roles && !roles.includes(session.user?.role)) return <Navigate to={homeFor(session)} replace />;
  return children;
}

function Home() {
  const { session } = useSession();
  return <Navigate to={homeFor(session)} replace />;
}

const school = (roles, el) => <Guard mode="school" roles={roles}>{el}</Guard>;
const ADMINISH = ["ADMIN", "OWNER"]; // Owner: dashboard, admins, campuses, billing, agency, activity log

function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route path="/forgot" element={<ForgotPassword />} />
      <Route path="/invite/:token" element={<AcceptInvite />} />
      <Route path="/reply/:token" element={<ParentReply />} />
      <Route path="/console/login" element={<ConsoleLogin />} />
      <Route path="/a/:slug" element={<AgencyLogin />} />

      <Route element={<Guard><Shell /></Guard>}>
        <Route path="/" element={<Home />} />
        <Route path="/profile" element={school(null, <Profile />)} />
        <Route path="/notices" element={school(null, <Notices />)} />
        <Route path="/audit" element={school(ADMINISH, <AuditLog />)} />

        <Route path="/console" element={<Guard mode="console"><ConsoleHome /></Guard>} />
        <Route path="/console/schools" element={<Guard mode="console"><Subscribers /></Guard>} />
        <Route path="/console/schools/:id" element={<Guard mode="console"><SchoolDetail /></Guard>} />
        <Route path="/console/plans" element={<Guard mode="console"><Plans /></Guard>} />
        <Route path="/console/invoices" element={<Guard mode="console"><Invoices /></Guard>} />
        <Route path="/console/settings" element={<Guard mode="console"><ConsoleSettings /></Guard>} />

        <Route path="/owner" element={school(["OWNER"], <Suspense fallback={<div className="p-6 text-sm text-slate-500">Loading dashboard…</div>}><OwnerHome /></Suspense>)} />
        <Route path="/owner/admins" element={school(["OWNER"], <Admins />)} />
        <Route path="/owner/campuses" element={school(["OWNER"], <Campuses />)} />
        <Route path="/owner/billing" element={school(["OWNER"], <Billing />)} />
        <Route path="/owner/agency" element={<Navigate to="/owner/settings?tab=agency" replace />} />
        <Route path="/owner/settings" element={school(["OWNER"], <Settings />)} />
        <Route path="/owner/announcements" element={school(["OWNER"], <Notices manage />)} />

        <Route path="/admin" element={school(["ADMIN"], <AdminHome />)} />
        <Route path="/admin/students" element={school(["ADMIN"], <Students />)} />
        <Route path="/admin/teachers" element={school(["ADMIN"], <Teachers />)} />
        <Route path="/admin/classes" element={school(["ADMIN"], <Classes />)} />
        <Route path="/admin/attendance" element={school(["ADMIN"], <AttendanceAdmin />)} />
        <Route path="/admin/fees" element={school(["ADMIN"], <Fees />)} />
        <Route path="/admin/notices" element={school(["ADMIN"], <Notices manage />)} />
        <Route path="/admin/messages" element={school(["ADMIN"], <Messages />)} />
        <Route path="/admin/settings" element={school(["ADMIN"], <Settings />)} />
        <Route path="/admin/timetable" element={school(["ADMIN"], <Timetable />)} />
        <Route path="/admin/cover" element={school(["ADMIN"], <Cover />)} />
        <Route path="/holidays" element={school(["ADMIN", "OWNER"], <Holidays />)} />
        <Route path="/explore" element={school(["ADMIN", "OWNER"], <Explore />)} />
        <Route path="/explore/sections/:id" element={school(["ADMIN", "OWNER"], <ExploreSection />)} />
        <Route path="/explore/teachers/:id" element={school(["ADMIN", "OWNER"], <ExploreTeacher />)} />
        <Route path="/leave" element={school(["TEACHER", "PARENT", "STUDENT"], <LeaveMessages />)} />
        <Route path="/admin/papers" element={school(["ADMIN"], <Lazy><PaperDesk /></Lazy>)} />
        <Route path="/admin/papers/:id" element={school(["ADMIN"], <Lazy><PaperDeskDetail /></Lazy>)} />
        <Route path="/teacher/papers" element={school(["TEACHER"], <Lazy><Papers /></Lazy>)} />
        <Route path="/teacher/papers/:id" element={school(["TEACHER"], <Lazy><PaperEditor /></Lazy>)} />

        <Route path="/teacher" element={school(["TEACHER"], <TeacherHome />)} />
        <Route path="/teacher/attendance/:section" element={school(["TEACHER"], <Register />)} />
        <Route path="/teacher/history" element={school(["TEACHER"], <History />)} />
        <Route path="/admin/register/:section" element={school(["ADMIN", "OWNER"], <Register readOnly />)} />
        <Route path="/teacher/corrections" element={school(["TEACHER"], <Corrections />)} />

        <Route path="/family" element={school(["PARENT", "STUDENT"], <Family />)} />
      </Route>
      <Route path="*" element={<Home />} />
    </Routes>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <BrowserRouter>
      <SessionProvider>
        <App />
      </SessionProvider>
    </BrowserRouter>
  </React.StrictMode>
);

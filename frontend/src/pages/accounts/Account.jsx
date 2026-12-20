
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import "./Account.css";

const API_URL = (
  import.meta.env.VITE_API_URL || "http://localhost:8000"
).replace(/\/$/, "");

function formatDate(value) {
  if (!value) return "Not available";

  const date = new Date(value);

  if (Number.isNaN(date.getTime())) {
    return "Not available";
  }

  return date.toLocaleDateString("en-US", {
    month: "long",
    day: "numeric",
    year: "numeric",
  });
}

export default function Account() {

  const navigate = useNavigate();

  const [profile, setProfile] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {

    const controller = new AbortController();

    async function fetchProfile() {

      try {

        const response = await fetch(
          `${API_URL}/api/account/profile`,
          {
            credentials: "include",
            cache: "no-store",
            signal: controller.signal,
          }
        );

        if (response.status === 401) {
          navigate("/login", { replace: true });
          return;
        }

        const data = await response.json();

        if (!response.ok) {
          throw new Error(
            data.detail || "Unable to load account."
          );
        }

        if (!controller.signal.aborted) {
          setProfile(data.profile);
        }

      } catch (err) {

        if (!controller.signal.aborted) {
          setError(
            err.message || "Unable to load account."
          );
        }

      } finally {

        if (!controller.signal.aborted) {
          setLoading(false);
        }
      }
    }

    fetchProfile();

    return () => controller.abort();

  }, [navigate]);

  if (loading) {
    return (
      <div className="account-loading">
        Loading your account...
      </div>
    );
  }

  if (error) {
    return (
      <main className="account-page">
        <div className="account-error">
          {error}
        </div>
      </main>
    );
  }

  if (!profile) return null;

  const initials = profile.full_name
    ? profile.full_name
        .trim()
        .split(/\s+/)
        .slice(0, 2)
        .map((part) => part[0])
        .join("")
        .toUpperCase()
    : profile.email?.[0]?.toUpperCase() || "?";

  return (

    <main className="account-page">
      <button type="button" className="account-back-button" onClick={() => navigate("/dashboard")}>← Dashboard</button>
      {/* PAGE HEADING */}

      <div className="account-heading">

        <div>

          <h1>My Account</h1>
        </div>

      </div>

      {/* PROFILE OVERVIEW */}

      <section className="account-profile-card">

        <div className="account-avatar">
          {profile.photo_url ? <img className="student-profile-photo" src={`${API_URL}${profile.photo_url}`} alt="Your profile photo" /> : initials}
        </div>

        <div className="account-profile-info">

          <h2>
            {profile.full_name || "Complete your profile"}
          </h2>

          <p>{profile.email}</p>

          <span className="account-member-since">
            Member since {formatDate(profile.created_at)}
          </span>

        </div>

        <button
          type="button"
          className="account-primary-button"
          onClick={() => navigate("/account/edit")}
        >
          Edit Profile →
        </button>

      </section>

      {/* PERSONAL INFORMATION */}

      <section className="account-section">

        <div className="account-section-heading">

          <div>
            <h2>Personal Information</h2>
          </div>

        </div>

        <div className="account-information-grid">

          <div className="account-info-item">
            <span>Full Name</span>
            <strong>
              {profile.full_name || "Not provided"}
            </strong>
          </div>

          <div className="account-info-item">
            <span>University Email</span>
            <strong>{profile.email}</strong>
          </div>

          <div className="account-info-item">
            <span>Student ID</span>
            <strong>
              {profile.student_id || "Not provided"}
            </strong>
          </div>

          <div className="account-info-item">
            <span>Department</span>
            <strong>
              {profile.department || "Not provided"}
            </strong>
          </div>

          <div className="account-info-item">
            <span>Degree / Program</span>
            <strong>
              {profile.program || "Not provided"}
            </strong>
          </div>

          <div className="account-info-item">
            <span>Phone Number</span>
            <strong>
              {profile.phone_number || "Not provided"}
            </strong>
          </div>

        </div>

      </section>

    </main>
  );
}

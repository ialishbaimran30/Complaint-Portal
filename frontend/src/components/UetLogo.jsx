import logo from "../assets/uet-lahore-official.png";

export default function UetLogo({ className = "" }) {
  return <img className={`uet-logo ${className}`} src={logo} alt="University of Engineering and Technology, Lahore" />;
}

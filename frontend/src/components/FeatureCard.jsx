export default function FeatureCard({ icon: Icon, title, description, tone }) {
  return <article className="feature-card"><div className={`feature-icon feature-${tone}`}><Icon size={18} strokeWidth={1.8} /></div><div><h3>{title}</h3><p>{description}</p></div></article>
}

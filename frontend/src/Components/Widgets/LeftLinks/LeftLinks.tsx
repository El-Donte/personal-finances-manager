import { NavLink } from 'react-router-dom';
import styles from './LeftLinks.module.scss';
export function LeftLinks({
  links,
}: {
  links: { name: string; link: string; logo: string }[];
}) {
  return (
    <nav className={styles.container} aria-label="Разделы">
      {links.map((item) => (
        <NavLink
          key={item.link}
          to={item.link}
          className={styles.linkContainer}
        >
          <img className={styles.logo} src={item.logo} alt="" />
          {item.name}
        </NavLink>
      ))}
    </nav>
  );
}

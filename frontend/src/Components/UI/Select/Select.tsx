import type { SelectHTMLAttributes } from 'react';
import styles from './Styles.module.scss';

interface SelectProps extends SelectHTMLAttributes<HTMLSelectElement> {
  options: {
    value: string;
    label: string;
  }[];
}

function SelectComponent({ options, className = '', ...props }: SelectProps) {
  return (
    <select className={`${styles.select} ${className}`} {...props}>
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.label}
        </option>
      ))}
    </select>
  );
}

export const Select = SelectComponent;

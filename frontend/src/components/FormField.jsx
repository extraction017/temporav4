import React, { useId } from 'react';

/**
 * Reusable form field component that wraps inputs in consistent styling
 * Handles text, number, datetime-local, and select input types
 */
const FormField = ({ 
  label, 
  type = 'text', 
  name, 
  value, 
  onChange, 
  required = false,
  placeholder = '',
  min,
  max,
  options = [] // For select inputs: [{ value: 'high', label: 'High' }, ...]
}) => {
  const id = useId();
  return (
    <div className="form-group">
      <label htmlFor={id}>{label}</label>
      {type === 'select' ? (
        <select 
          id={id}
          name={name} 
          value={value} 
          onChange={onChange}
          required={required}
        >
          {options.map(option => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
      ) : (
        <input
          id={id}
          type={type}
          name={name}
          value={value}
          onChange={onChange}
          required={required}
          placeholder={placeholder}
          min={min}
          max={max}
        />
      )}
    </div>
  );
};

export default FormField;

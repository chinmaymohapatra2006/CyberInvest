import React from "react";

export interface PlaceholderNoticeProps {
  title: string;
  description: string;
}

export const PlaceholderNotice: React.FC<PlaceholderNoticeProps> = ({
  title,
  description
}) => {
  return (
    <div className="notice-box" role="note">
      <strong>{title}</strong>
      <span>{description}</span>
    </div>
  );
};

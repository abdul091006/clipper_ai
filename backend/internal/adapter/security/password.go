package security

import "golang.org/x/crypto/bcrypt"

const DefaultBcryptCost = 12

type BcryptPasswordHasher struct {
	cost int
}

func NewBcryptPasswordHasher(cost int) *BcryptPasswordHasher {
	if cost == 0 {
		cost = DefaultBcryptCost
	}
	return &BcryptPasswordHasher{cost: cost}
}

func (hasher *BcryptPasswordHasher) Hash(password string) (string, error) {
	hash, err := bcrypt.GenerateFromPassword([]byte(password), hasher.cost)
	if err != nil {
		return "", err
	}
	return string(hash), nil
}

func (hasher *BcryptPasswordHasher) Compare(password string, encodedHash string) error {
	return bcrypt.CompareHashAndPassword([]byte(encodedHash), []byte(password))
}
